"""Joker infrastructure (roadmap M3): per-run instances, stage hooks, retriggers, copiers,
state changes, and a data-driven test joker that runs through every stage."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from typing import ClassVar

import pytest

from balatro.actions import Discard, SelectBlind
from balatro.bosses import scoring_jokers
from balatro.content.loader import ContentError, _coerce, load_content
from balatro.content.registry import ContentStore, Registry
from balatro.content.schema import JokerDef
from balatro.engine import _finish_round, initial_hand_levels, new_run, step
from balatro.hands import evaluate
from balatro.jokers import (
    JOKER_CLASSES,
    Effect,
    JokerBase,
    JokerContext,
    JokerInstance,
    apply_updates,
    bind_jokers,
    fire,
    make_joker,
)
from balatro.scoring import score_hand
from tests.helpers import cards, started_run

STORE = load_content()

PARAMS = {
    "chips": 3,  # on_hand_played
    "mult": 1,  # on_card_scored, per repeat
    "retrigger": 1,  # extra repeats of each scoring card
    "held_x": 1.0,  # on_card_held (neutral unless a test changes it)
    "held_retrigger": 0,  # extra repeats of each held card
    "independent_chips": 5,  # on_independent
    "discard_money": 2,  # on_discard
    "round_money": 4,  # on_round_end
    "sell": 1,  # sell bonus gained at round end
}


class Probe(JokerBase):
    """A test joker. Every number it uses comes from its data parameters."""

    id: ClassVar[str] = "probe"

    def on_hand_played(self, ctx, played, scoring_cards):  # type: ignore[no-untyped-def]
        return Effect(chips=self.params["chips"])

    def on_card_scored(self, ctx, card, played):  # type: ignore[no-untyped-def]
        return Effect(mult=self.params["mult"])

    def retriggers(self, ctx, card, played, scoring_cards):  # type: ignore[no-untyped-def]
        return int(self.params["retrigger"])

    def on_card_held(self, ctx, card):  # type: ignore[no-untyped-def]
        return Effect(x_mult=self.params["held_x"])

    def held_retriggers(self, ctx, card):  # type: ignore[no-untyped-def]
        return int(self.params["held_retrigger"])

    def on_independent(self, ctx, played, scoring_cards):  # type: ignore[no-untyped-def]
        return Effect(chips=self.params["independent_chips"])

    def on_discard(self, ctx, discarded):  # type: ignore[no-untyped-def]
        return Effect(money=int(self.params["discard_money"]))

    def on_blind_select(self, ctx):  # type: ignore[no-untyped-def]
        return Effect(counter=1)

    def on_round_end(self, ctx):  # type: ignore[no-untyped-def]
        return Effect(money=int(self.params["round_money"]), sell=int(self.params["sell"]))


def _probe_store(copyable: bool = True, params: dict[str, float] | None = None) -> ContentStore:
    """The real content plus one test joker whose numbers are data (its params)."""
    jokers = {jid: STORE.jokers[jid] for jid in STORE.jokers}
    jokers["probe"] = JokerDef(
        id="probe",
        name="Probe",
        cost=None,
        rarity="common",
        unlock="start",
        effect_type="misc",
        trigger="none",
        text="test joker",
        impl="probe",
        status="implemented",
        copyable=copyable,
        params=dict(PARAMS if params is None else params),
    )
    return replace(STORE, jokers=Registry.from_mapping("joker", jokers))


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> ContentStore:
    monkeypatch.setitem(JOKER_CLASSES, "probe", Probe)
    return _probe_store()


def _pair_hand():  # type: ignore[no-untyped-def]
    played = cards("10H", "10S", "2C", "4D", "7H")  # a pair of tens; three cards held
    return played, evaluate(played)


def _ctx() -> JokerContext:
    return JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=1)


def _score(store: ContentStore, instances, held=()):  # type: ignore[no-untyped-def]
    played, hand = _pair_hand()
    return score_hand(
        played,
        hand,
        initial_hand_levels(store),
        bind_jokers(instances, store),
        _ctx(),
        store,
        held=list(held),
    )


# --- instances ------------------------------------------------------------------------------


def test_joker_instance_is_immutable_and_starts_at_zero():
    joker = make_joker("joker")
    assert joker == JokerInstance(id="joker")
    with pytest.raises(FrozenInstanceError):
        joker.perish_rounds = 3  # type: ignore[misc]


def test_apply_updates_returns_new_instances_and_leaves_the_old_ones():
    before = (make_joker("joker"), make_joker("joker"))
    after = apply_updates(before, [(1, 2, 3, False)])
    assert after[1].counter == 2 and after[1].sell_bonus == 3
    assert before[1].counter == 0 and before[1].sell_bonus == 0
    assert after[0] is before[0]


# --- scoring stages -------------------------------------------------------------------------


def test_every_scoring_stage_runs_for_a_data_driven_joker(store):
    levels = initial_hand_levels(store)
    base = levels[evaluate(cards("10H", "10S")).hand_type]
    breakdown = _score(store, [make_joker("probe")], held=cards("2C", "4D", "7H"))
    sources = [s.source for s in breakdown.steps]
    # on_hand_played (chips), on_card_scored once per scoring card (mult), each with one retrigger
    assert "joker:probe" in sources
    assert "joker:probe:card:0" in sources and "joker:probe:retrigger1:card:0" in sources
    assert "joker:probe:retrigger1:card:1" in sources
    # the held cards run their hook (neutral here), and the independent hook runs last
    assert any(s.startswith("joker:probe:held") for s in sources)
    assert sources[-1] == "joker:probe"  # on_independent is the last joker step
    # chips: base + hand chips 3 + 4 scoring repeats of 10 + independent 5
    assert breakdown.chips == base.chips + 3 + 4 * 10 + 5
    # mult: base + 4 repeats of +1
    assert breakdown.mult == base.mult + 4
    assert breakdown.total == int(breakdown.chips * breakdown.mult)


def test_held_retriggers_repeat_each_held_card(store):
    store = _probe_store(params={**PARAMS, "held_retrigger": 1, "held_x": 2.0})
    breakdown = _score(store, [make_joker("probe")], held=cards("2C", "4D", "7H"))
    held_steps = [
        s for s in breakdown.steps if s.source.startswith("joker:probe") and "held" in s.source
    ]
    assert len(held_steps) == 3 * 2  # three held cards, each repeated once


def test_disabled_joker_is_skipped_but_keeps_its_slot(store):
    bound = bind_jokers([make_joker("probe"), make_joker("probe")], store)
    played, hand = _pair_hand()
    breakdown = score_hand(
        played,
        hand,
        initial_hand_levels(store),
        (bound[0].with_disabled(), bound[1]),
        _ctx(),
        store,
    )
    one_live = _score(store, [make_joker("probe")])
    probe_steps = [s for s in breakdown.steps if s.source.startswith("joker:probe")]
    assert len(probe_steps) == len(
        [s for s in one_live.steps if s.source.startswith("joker:probe")]
    )


def test_crimson_heart_marks_one_joker_disabled_without_moving_the_others(store):
    state = started_run(42, store)
    state = replace(
        state,
        jokers=(make_joker("probe"), make_joker("probe")),
        round=replace(state.round, disabled_joker=1),
    )
    bound = bind_jokers(state.jokers, store)
    shaped = scoring_jokers(state, bound)
    assert len(shaped) == 2
    assert [j.disabled for j in shaped] == [False, True]


# --- discard, blind select and round end ----------------------------------------------------


def test_discard_pays_the_joker_once_per_discard_action(store):
    state = started_run(42, store)
    state = replace(state, jokers=(make_joker("probe"),))
    before = state.money
    after = step(state, store, Discard((0,))).state
    assert after.money == before + PARAMS["discard_money"]


def test_blind_select_increments_the_counter_of_each_joker(store):
    state = replace(new_run(42, store), jokers=(make_joker("probe"), make_joker("joker")))
    after = step(state, store, SelectBlind()).state
    assert after.jokers[0].counter == 1
    assert after.jokers[1].counter == 0  # the stock joker has no blind-select hook


def test_round_end_pays_money_and_grows_the_sell_bonus(store):
    state = started_run(42, store)
    state = replace(state, jokers=(make_joker("probe"),))
    before = state.money
    after, entries = _finish_round(state, store, won=True)
    assert ("Probe", PARAMS["round_money"]) in entries
    assert after.money >= before + PARAMS["round_money"]
    assert after.jokers[0].sell_bonus == PARAMS["sell"]


def test_skipping_a_blind_does_not_fire_blind_select(store):
    state = replace(new_run(42, store), jokers=(make_joker("probe"),))
    after = step(state, store, SelectBlind(skip=True)).state
    assert after.jokers[0].counter == 0


# --- copiers --------------------------------------------------------------------------------


def test_blueprint_copies_the_joker_to_its_right(store):
    bound = bind_jokers([make_joker("blueprint"), make_joker("probe")], store)
    assert isinstance(bound[0], Probe) and bound[0].is_copy
    assert not bound[1].is_copy


def test_brainstorm_copies_the_leftmost_joker_and_is_inert_when_leftmost(store):
    copies = bind_jokers([make_joker("probe"), make_joker("brainstorm")], store)
    assert isinstance(copies[1], Probe) and copies[1].is_copy
    inert = bind_jokers([make_joker("brainstorm"), make_joker("probe")], store)
    assert type(inert[0]) is JOKER_CLASSES["brainstorm"]


def test_a_copy_takes_the_copiers_edition_and_no_stickers(store):
    source = make_joker("probe", stickers=("eternal",))
    bound = bind_jokers([make_joker("blueprint", edition="foil"), source], store)
    assert bound[0].edition == "foil"
    assert bound[0].stickers == ()


def test_copies_chain_through_copiers(store):
    bound = bind_jokers(
        [make_joker("blueprint"), make_joker("blueprint"), make_joker("probe")], store
    )
    assert isinstance(bound[0], Probe) and bound[0].is_copy
    assert isinstance(bound[1], Probe) and bound[1].is_copy
    assert not bound[2].is_copy


def test_copiers_that_copy_each_other_do_nothing(store):
    bound = bind_jokers([make_joker("blueprint"), make_joker("brainstorm")], store)
    assert type(bound[0]) is JOKER_CLASSES["blueprint"]
    assert type(bound[1]) is JOKER_CLASSES["brainstorm"]


def test_an_uncopyable_joker_is_not_copied(monkeypatch):
    monkeypatch.setitem(JOKER_CLASSES, "probe", Probe)
    store = _probe_store(copyable=False)
    bound = bind_jokers([make_joker("blueprint"), make_joker("probe")], store)
    assert type(bound[0]) is JOKER_CLASSES["blueprint"]


def test_a_debuffed_joker_is_not_copied(store):
    debuffed = make_joker("probe", stickers=("perishable",))
    debuffed = replace(debuffed, perish_rounds=5)
    bound = bind_jokers([make_joker("blueprint"), debuffed], store)
    assert type(bound[0]) is JOKER_CLASSES["blueprint"]


def test_a_copy_never_changes_its_own_state(store):
    """Blueprint copies Probe's round-end hook: Probe gains its sell bonus, the copy does not, but
    the copy still pays its money."""
    jokers = (make_joker("blueprint"), make_joker("probe"))
    result = fire(jokers, store, lambda j: j.on_round_end(_ctx()))
    assert result.jokers[0].sell_bonus == 0
    assert result.jokers[1].sell_bonus == PARAMS["sell"]
    assert result.money == 2 * PARAMS["round_money"]


def test_a_copy_scores_with_the_source_and_its_own_edition(store):
    jokers = [make_joker("blueprint", edition="foil"), make_joker("probe")]
    breakdown = _score(store, jokers)
    sources = [s.source for s in breakdown.steps]
    # the copy and the original each run on_hand_played and on_independent
    assert sources.count("joker:probe") == 4
    assert "joker:probe:edition:foil" in sources  # the copy's Foil, from the copier's edition


# --- state changes ---------------------------------------------------------------------------


def test_fire_skips_debuffed_jokers(store):
    debuffed = replace(make_joker("probe", stickers=("perishable",)), perish_rounds=5)
    result = fire((debuffed,), store, lambda j: j.on_discard(_ctx(), []))
    assert result.money == 0
    assert result.jokers == (debuffed,)


def test_a_joker_pays_in_its_entries_by_name(store):
    result = fire((make_joker("probe"),), store, lambda j: j.on_round_end(_ctx()))
    assert result.entries == (("Probe", PARAMS["round_money"]),)


# --- data parameters -------------------------------------------------------------------------


def test_joker_params_load_as_numbers_and_default_empty():
    assert STORE.jokers["joker"].params == {}
    assert _coerce({"chips": 3}, dict[str, float], "x") == {"chips": 3.0}
    with pytest.raises(ContentError):
        _coerce([1, 2], dict[str, float], "x")


def test_an_unknown_joker_id_is_reported_when_binding(store):
    with pytest.raises(KeyError):
        bind_jokers([JokerInstance(id="no_such_joker")], store)
