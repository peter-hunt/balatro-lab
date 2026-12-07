"""The scoring trace: one line per activation, labelled by card, retrigger, held card or joker,
and Brainstorm's copy follows the joker order as it stands (moves are allowed between hands)."""
from __future__ import annotations

from dataclasses import replace

from balatro.actions import MoveJoker
from balatro.cli.render import score_lines
from balatro.content.loader import load_content
from balatro.engine import initial_hand_levels, legal_actions, step
from balatro.hands import evaluate
from balatro.jokers import JOKER_CLASSES, JokerContext, bind_jokers, make_joker
from balatro.scoring import score_hand
from tests.helpers import card, cards, started_run
from tests.test_joker_infra import PARAMS, Probe, _probe_store

STORE = load_content()


def _trace(played, held, jokers, store=STORE):  # type: ignore[no-untyped-def]
    hand = evaluate(played)
    ctx = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=len(jokers))
    result = score_hand(
        played,
        hand,
        initial_hand_levels(store),
        bind_jokers(jokers, store),
        ctx,
        store,
        held=held,
    )
    return score_lines(result.steps, played, held, store)


def test_each_card_and_its_enhancement_get_their_own_line():
    lines = _trace([card("5S", enhancement="bonus"), card("5H")], [], [])
    assert any("5" in line and "Bonus" in line for line in lines)
    # chips from each scoring card (2), and the Bonus enhancement adds its own chips (1)
    assert sum("Chips" in line for line in lines) == 3


def test_a_joker_on_a_card_names_the_card(monkeypatch):
    monkeypatch.setitem(JOKER_CLASSES, "probe", Probe)
    store = _probe_store()
    lines = _trace(cards("10H", "10S"), [], [make_joker("probe")], store)
    assert any("Probe on" in line and "Mult" in line for line in lines)
    assert any("Probe" in line and "Chips" in line and "on " not in line for line in lines)


def test_retriggers_are_labelled_as_repeats(monkeypatch):
    monkeypatch.setitem(JOKER_CLASSES, "probe", Probe)
    store = _probe_store()
    lines = _trace(cards("10H", "10S"), [], [make_joker("probe")], store)
    assert any("(retrigger 1)" in line for line in lines)


def test_steel_on_a_held_card_and_joker_on_held_are_labelled(monkeypatch):
    monkeypatch.setitem(JOKER_CLASSES, "probe", Probe)
    store = _probe_store(params={**PARAMS, "held_x": 2.0})
    held = [card("7H", enhancement="steel")]
    lines = _trace(cards("10H", "10S"), held, [make_joker("probe")], store)
    assert any("held" in line and "Steel" in line and "X1.5" in line for line in lines)
    assert any("Probe on held" in line and "X2" in line for line in lines)


def test_gold_seal_money_is_shown_on_its_card():
    lines = _trace([card("5S", seal="gold"), card("5H")], [], [])
    assert any("Gold" in line and "$3" in line for line in lines)


def test_brainstorm_follows_a_move_made_between_hands(monkeypatch):
    monkeypatch.setitem(JOKER_CLASSES, "probe", Probe)
    store = _probe_store()
    state = replace(started_run(42, store), jokers=(make_joker("probe"), make_joker("brainstorm")))
    # Brainstorm copies the probe while the probe is leftmost.
    assert type(bind_jokers(state.jokers, store)[1]) is Probe
    move = MoveJoker(1, 0)
    assert move in legal_actions(state)  # reordering is allowed in the playing phase
    moved = step(state, store, move).state
    # Brainstorm is now leftmost: it copies itself, so it does nothing.
    assert type(bind_jokers(moved.jokers, store)[0]) is JOKER_CLASSES["brainstorm"]


def test_copied_jokers_and_repeats_are_marked(monkeypatch):
    monkeypatch.setitem(JOKER_CLASSES, "probe", Probe)
    store = _probe_store()
    lines = _trace(cards("10H", "10S"), [], [make_joker("blueprint"), make_joker("probe")], store)
    assert any("Probe (copied)" in line for line in lines)
    assert any("(retrigger 1): repeats" in line for line in lines)


def test_lucky_money_and_gold_seal_show_as_one_money_line(monkeypatch):
    """A Lucky Card that pays its $20 with a Gold Seal shows one line, +$23, not +$20 and +$3."""
    from balatro import scoring

    real = scoring._card_chance
    monkeypatch.setattr(
        scoring, "_card_chance", lambda ctx, key, n: "lucky|money" in key or real(ctx, key, n)
    )
    played = [card("KS", enhancement="lucky", seal="gold")]
    lines = _trace(played, [], [])
    money = [line for line in lines if "$" in line]
    assert len(money) == 1
    assert "Lucky + Gold seal" in money[0] and "+$23" in money[0]


def test_gold_seal_alone_keeps_its_own_line(monkeypatch):
    from balatro import scoring

    monkeypatch.setattr(scoring, "_card_chance", lambda ctx, key, n: False)
    played = [card("KS", enhancement="lucky", seal="gold")]
    money = [line for line in _trace(played, [], []) if "$" in line]
    assert len(money) == 1 and "Gold seal" in money[0] and "+$3" in money[0]
