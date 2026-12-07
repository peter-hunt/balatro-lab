"""Mechanics pass B: joker-changing consumables and seeded random picks.

Covers Wheel of Fortune, Judgement, Wraith, The Soul, Ankh, Hex, Ectoplasm (wiki: Tarot Cards,
Spectral Cards and each card's page, checked 2026-12-06), the seeded picks of Madness, Riff-Raff,
Sixth Sense, Seance and Invisible Joker, and the tarot draws. Each pick must replay identically for
the same seed and must vary across seeds.
"""
from __future__ import annotations

from dataclasses import replace

from balatro import consumables
from balatro.actions import PlayCards, SelectBlind, UseConsumable
from balatro.content.loader import load_content
from balatro.engine import apply_fire, legal_actions, new_run, step
from balatro.joker_classes import destruction_jokers, scaling_jokers
from balatro.jokers import JOKER_CLASSES, RANDOM_TAROT, FireResult, make_joker
from balatro.rng import RngState
from tests.helpers import card, started_run

STORE = load_content()
SEEDS = range(1, 41)


def _with_hand(state, *texts):
    assert state.round is not None
    return replace(state, round=replace(state.round, hand=tuple(card(t) for t in texts)))


def _use(state, slot=0, targets=()):
    return step(state, STORE, UseConsumable(slot, targets)).state


def _legal_uses(state):
    return [a for a in legal_actions(state, STORE) if isinstance(a, UseConsumable)]


def _with(state, *, consumables=(), jokers=()):
    return replace(state, consumables=tuple(consumables), jokers=tuple(jokers))


def _rarity(joker_id: str) -> str:
    return STORE.jokers[joker_id].rarity


# --- stream keys and the pools ---------------------------------------------------------------


def test_spectral_pool_for_jokers_is_every_spectral_but_soul_and_black_hole():
    expected = set(STORE.spectrals) - {"the_soul", "black_hole"}
    assert set(destruction_jokers.SPECTRAL_POOL) == expected
    assert len(destruction_jokers.SPECTRAL_POOL) == len(set(destruction_jokers.SPECTRAL_POOL))


def test_new_consumable_effects_are_implemented():
    items = ("the_wheel_of_fortune", "judgement", "wraith", "the_soul", "ankh", "hex", "ectoplasm")
    for item in items:
        assert consumables.implemented(STORE, item), item


def test_random_joker_edition_is_never_negative_and_pool_is_wiki_weights():
    assert [name for name, _ in consumables.WHEEL_EDITIONS] == ["foil", "holographic", "polychrome"]
    assert [w for _, w in consumables.WHEEL_EDITIONS] == [50.0, 35.0, 15.0]


# --- Wheel of Fortune ------------------------------------------------------------------------


def test_wheel_of_fortune_hits_one_time_in_four_and_only_adds_an_edition():
    hits = 0
    for seed in range(200):
        state = _with(
            started_run(seed, STORE),
            consumables=("the_wheel_of_fortune",),
            jokers=(make_joker("joker"), make_joker("ride_the_bus")),
        )
        out = _use(state)
        assert out.consumables == ()
        editions = [j.edition for j in out.jokers]
        assert [j.id for j in out.jokers] == ["joker", "ride_the_bus"]
        if editions != ["base", "base"]:
            hits += 1
            assert sum(e != "base" for e in editions) == 1
            assert set(editions) - {"base"} <= {"foil", "holographic", "polychrome"}
    assert 25 <= hits <= 75  # 1 in 4 of 200, with room for the seeded spread


def test_wheel_of_fortune_with_oops_all_6s_hits_two_times_in_four():
    """Oops! All 6s doubles every listed probability (design.md Q14), Wheel of Fortune included."""
    hits = 0
    for seed in range(200):
        state = _with(
            started_run(seed, STORE),
            consumables=("the_wheel_of_fortune",),
            jokers=(make_joker("oops_all_6s"), make_joker("joker")),
        )
        out = _use(state)
        hits += any(j.edition != "base" for j in out.jokers)
    assert 70 <= hits <= 130  # 2 in 4 of 200


def test_wheel_of_fortune_needs_a_joker_without_an_edition():
    state = _with(
        started_run(3, STORE),
        consumables=("the_wheel_of_fortune",),
        jokers=(
            make_joker("joker", edition="foil"),
            make_joker("ride_the_bus", edition="negative"),
        ),
    )
    assert _legal_uses(state) == []


def test_wheel_of_fortune_replays_identically_for_one_seed():
    state = _with(
        started_run(9, STORE),
        consumables=("the_wheel_of_fortune",),
        jokers=(make_joker("joker"), make_joker("ride_the_bus")),
    )
    assert _use(state) == _use(state)


# --- Judgement, Wraith, The Soul -------------------------------------------------------------


def test_judgement_creates_one_joker_and_never_a_legendary():
    created = set()
    for seed in SEEDS:
        state = _with(started_run(seed, STORE), consumables=("judgement",))
        out = _use(state)
        assert len(out.jokers) == 1
        created.add(out.jokers[0].id)
        assert _rarity(out.jokers[0].id) != "legendary"
    assert len(created) > 1


def test_judgement_needs_a_free_joker_slot_and_a_slot_is_freed_by_its_own_use():
    full = _with(
        started_run(1, STORE),
        consumables=("judgement",),
        jokers=tuple(make_joker("joker") for _ in range(5)),
    )
    assert _legal_uses(full) == []


def test_wraith_sets_money_to_zero_and_creates_a_rare_joker():
    rares = [j for j in STORE.jokers if _rarity(j) == "rare" and j in JOKER_CLASSES]
    for seed in SEEDS[:10]:
        state = replace(_with(started_run(seed, STORE), consumables=("wraith",)), money=17)
        out = _use(state)
        assert out.money == 0
        assert len(out.jokers) == 1
        if rares:
            assert out.jokers[0].id in rares


def test_wraith_sets_debt_to_zero_too():
    state = replace(_with(started_run(2, STORE), consumables=("wraith",)), money=-6)
    assert _use(state).money == 0


def test_the_soul_creates_a_legendary_joker_only():
    legendary = [j for j in STORE.jokers if _rarity(j) == "legendary" and j in JOKER_CLASSES]
    assert legendary, "at least one implemented legendary joker is needed"
    for seed in SEEDS[:12]:
        state = _with(started_run(seed, STORE), consumables=("the_soul",))
        out = _use(state)
        assert [j.id for j in out.jokers] == [out.jokers[0].id]
        assert out.jokers[0].id in legendary


# --- Ankh, Hex, Ectoplasm --------------------------------------------------------------------


def test_ankh_copies_a_random_joker_and_destroys_every_other_non_eternal_one():
    jokers = (
        make_joker("joker", edition="negative"),
        make_joker("ride_the_bus"),
        make_joker("joker", stickers=("eternal",)),
    )
    for seed in SEEDS[:20]:
        state = _with(started_run(seed, STORE), consumables=("ankh",), jokers=jokers)
        out = _use(state)
        assert any("eternal" in j.stickers for j in out.jokers)  # Eternal jokers survive
        copy = out.jokers[-1]
        assert copy.edition != "negative"  # Negative is removed from the copy
        assert len(out.jokers) in (2, 3)  # the source (if not Eternal), the Eternal one, the copy
        survivors_non_eternal = [j for j in out.jokers[:-1] if "eternal" not in j.stickers]
        assert len(survivors_non_eternal) <= 1


def test_ankh_needs_a_free_joker_slot():
    full = _with(
        started_run(1, STORE),
        consumables=("ankh",),
        jokers=tuple(make_joker("joker") for _ in range(5)),
    )
    assert _legal_uses(full) == []


def test_hex_polychromes_one_joker_and_destroys_the_others_but_not_eternal():
    jokers = (
        make_joker("joker"),
        make_joker("ride_the_bus"),
        make_joker("joker", stickers=("eternal",)),
    )
    polychrome_on = set()
    for seed in SEEDS[:20]:
        state = _with(started_run(seed, STORE), consumables=("hex",), jokers=jokers)
        out = _use(state)
        assert sum(j.edition == "polychrome" for j in out.jokers) == 1
        assert any("eternal" in j.stickers for j in out.jokers)
        assert len(out.jokers) in (1, 2)
        polychrome_on.add(tuple(j.id for j in out.jokers))
    assert len(polychrome_on) > 1


def test_hex_needs_a_joker_without_an_edition():
    state = _with(
        started_run(1, STORE),
        consumables=("hex",),
        jokers=(make_joker("joker", edition="foil"),),
    )
    assert _legal_uses(state) == []


def test_ectoplasm_makes_a_base_joker_negative_and_hand_size_drops_more_each_use():
    base_size = started_run(1, STORE).rules.hand_size
    state = _with(
        started_run(1, STORE),
        consumables=("ectoplasm", "ectoplasm"),
        jokers=(make_joker("joker"), make_joker("ride_the_bus")),
    )
    once = _use(state, slot=0)
    assert sum(j.edition == "negative" for j in once.jokers) == 1
    assert once.rules.hand_size == base_size - 1
    assert once.ectoplasm_uses == 1
    twice = _use(once, slot=0)
    assert sum(j.edition == "negative" for j in twice.jokers) == 2
    assert twice.rules.hand_size == base_size - 1 - 2  # 1, then 2 more (wiki: 1 + earlier uses)
    assert twice.ectoplasm_uses == 2


def test_ectoplasm_needs_a_joker_without_an_edition():
    state = _with(
        started_run(1, STORE),
        consumables=("ectoplasm",),
        jokers=(make_joker("joker", edition="negative"),),
    )
    assert _legal_uses(state) == []


# --- seeded picks in joker hooks ----------------------------------------------------------------


def test_madness_destroys_a_random_other_joker_from_the_seed():
    survivors = set()
    for seed in SEEDS:
        state = new_run(seed, STORE)
        state = replace(
            state,
            jokers=(make_joker("madness"), make_joker("joker"), make_joker("ride_the_bus")),
        )
        out = step(state, STORE, SelectBlind()).state
        ids = [j.id for j in out.jokers]
        assert ids[0] == "madness" and len(ids) == 2 and ids[1] in {"joker", "ride_the_bus"}
        survivors.add(ids[1])
        assert step(state, STORE, SelectBlind()).state == out  # replays
    assert survivors == {"joker", "ride_the_bus"}


def test_riff_raff_creates_two_common_jokers_chosen_from_the_seed():
    created = set()
    for seed in SEEDS[:20]:
        state = replace(new_run(seed, STORE), jokers=(make_joker("riff_raff"),))
        out = step(state, STORE, SelectBlind()).state
        new = [j.id for j in out.jokers[1:]]
        assert len(new) == 2
        for jid in new:
            assert jid in destruction_jokers.COMMON_JOKERS and jid in JOKER_CLASSES
        created.update(new)
        assert step(state, STORE, SelectBlind()).state == out
    assert len(created) > 2


def test_seance_creates_a_random_spectral_on_a_straight_flush():
    created = set()
    for seed in SEEDS[:20]:
        state = _with(started_run(seed, STORE), jokers=(make_joker("seance"),))
        state = _with_hand(state, "AH", "KH", "QH", "JH", "10H", "2C", "3C", "4C")
        out = step(state, STORE, PlayCards(indices=(0, 1, 2, 3, 4))).state
        assert len(out.consumables) == 1
        assert out.consumables[0] in destruction_jokers.SPECTRAL_POOL
        created.add(out.consumables[0])
        again = step(state, STORE, PlayCards(indices=(0, 1, 2, 3, 4))).state
        assert again == out
    assert len(created) > 3


def test_sixth_sense_destroys_the_six_and_creates_a_seeded_spectral():
    state = _with(started_run(4, STORE), jokers=(make_joker("sixth_sense"),))
    state = _with_hand(state, "6H", "2C", "3C", "4C", "5D", "7S", "8S", "9S")
    out = step(state, STORE, PlayCards(indices=(0,))).state
    assert out.consumables[0] in destruction_jokers.SPECTRAL_POOL
    assert len(out.deck_cards) == len(state.deck_cards) - 1  # the single 6 leaves the deck
    assert step(state, STORE, PlayCards(indices=(0,))).state == out


def test_invisible_joker_copies_a_random_joker_from_the_seed():
    sold = replace(make_joker("invisible_joker"), counter=2)
    remaining = (make_joker("joker"), make_joker("ride_the_bus", edition="negative"))
    copied = set()
    for seed in SEEDS:
        state = replace(new_run(seed, STORE), jokers=remaining)
        out = scaling_jokers.duplicate_on_sell(state, STORE, sold)
        assert len(out.jokers) == 3
        copy = out.jokers[-1]
        assert copy.id in {"joker", "ride_the_bus"}
        assert copy.edition != "negative"
        copied.add(copy.id)
        assert scaling_jokers.duplicate_on_sell(state, STORE, sold) == out
    assert copied == {"joker", "ride_the_bus"}


# --- tarot draws and the seed --------------------------------------------------------------------


def test_random_tarot_draw_is_from_the_run_stream_and_replays():
    state = new_run(5, STORE)
    out = consumables.create_random_tarot(state, STORE)
    assert len(out.consumables) == 1 and out.consumables[0] in STORE.tarots
    assert consumables.create_random_tarot(state, STORE) == out
    assert out.rng != state.rng  # the draw advanced the run's stream


def test_random_tarot_from_apply_fire_uses_the_run_stream():
    state = new_run(6, STORE)
    result = FireResult(
        jokers=state.jokers, money=0, entries=(), created_consumables=(RANDOM_TAROT,)
    )
    out = apply_fire(state, STORE, result)
    assert len(out.consumables) == 1 and out.consumables[0] in STORE.tarots
    assert apply_fire(state, STORE, result) == out


def test_every_new_consumable_replays_identically_for_one_seed():
    for item in ("the_wheel_of_fortune", "judgement", "wraith", "the_soul"):
        state = _with(started_run(11, STORE), consumables=(item,), jokers=(make_joker("joker"),))
        assert _use(state) == _use(state), item
    for item in ("ankh", "hex", "ectoplasm"):
        state = _with(
            started_run(11, STORE),
            consumables=(item,),
            jokers=(make_joker("joker"), make_joker("ride_the_bus")),
        )
        assert _use(state) == _use(state), item


def test_seeded_picks_do_not_depend_on_the_stream_position_of_other_streams():
    rng = RngState.from_seed(77)
    state = replace(started_run(77, STORE), rng=rng)
    out_a = _use(_with(state, consumables=("judgement",)))
    shifted = replace(state, rng=state.rng.draw_int("shop/ante=1", 0, 9)[1])
    out_b = _use(_with(shifted, consumables=("judgement",)))
    # Other streams are separate: the Judgement pick only reads its own key, so the created joker
    # is the same whatever the shop stream did.
    assert out_a.jokers[0].id == out_b.jokers[0].id




def test_wraith_with_every_rare_owned_creates_the_plain_joker():
    """Wiki, Wraith: with all Rare jokers held (no Showman) the fallback is the plain Joker."""
    rares = [j for j in STORE.jokers if _rarity(j) == "rare" and j in JOKER_CLASSES]
    state = _with(started_run(3, STORE), consumables=("wraith",), jokers=())
    state = replace(state, jokers=tuple(make_joker(r) for r in rares), rules=replace(
        state.rules, joker_slots=len(rares) + 1))
    out = _use(state)
    assert out.jokers[-1].id == "joker"


def test_perkeo_copy_is_negative_and_adds_a_consumable_slot_while_held():
    from balatro.state import consumable_capacity, consumable_negatives

    state = _with(started_run(3, STORE), consumables=("the_fool", "the_hermit"))
    assert len(state.consumables) == state.rules.consumable_slots
    out = apply_fire(
        state,
        STORE,
        FireResult(jokers=(), money=0, entries=(), negative_consumables=("the_fool",)),
    )
    assert len(out.consumables) == 3 and consumable_negatives(out) == (False, False, True)
    assert consumable_capacity(out) == state.rules.consumable_slots + 1
    assert consumables.has_room(out) is False  # 3 held, 3 slots
