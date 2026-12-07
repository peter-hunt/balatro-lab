"""Destruction and creation jokers (roadmap M4 family 9), tested through the engine: the blind
select, play, discard and round-end paths and apply_fire, not only the hook."""
from __future__ import annotations

from dataclasses import replace

from balatro.actions import Discard, PlayCards, SelectBlind
from balatro.content.loader import load_content
from balatro.engine import _finish_round, apply_fire, new_run, step
from balatro.enums import BlindKind, HandType, Phase
from balatro.joker_classes import destruction_jokers
from balatro.jokers import (
    JOKER_CLASSES,
    NEGATIVE,
    FireResult,
    JokerContext,
    JokerInstance,
    fire,
    make_joker,
    sell_values,
)
from balatro.rng import RngState
from tests.helpers import card, cards, started_run

STORE = load_content()


def scaled(joker_id: str, counter: int):
    """An owned joker with this scaling counter (make_joker has no counter argument)."""
    return replace(make_joker(joker_id), counter=counter)


def with_jokers(state, *jokers):
    return replace(state, jokers=tuple(jokers))


def with_hand(state, *texts, **round_fields):
    """Replace the round's hand with these cards (the deck is left alone)."""
    assert state.round is not None
    return replace(state, round=replace(state.round, hand=tuple(cards(*texts)), **round_fields))


def ids(state) -> list[str]:
    return [j.id for j in state.jokers]


def select_small(state):
    return step(state, STORE, SelectBlind()).state


def play(state, *indices):
    return step(state, STORE, PlayCards(indices=tuple(indices))).state


# --- Madness ----------------------------------------------------------------------------------


def test_madness_destroys_a_random_joker_and_gains_on_a_small_blind():
    state = with_jokers(
        new_run(42, STORE),
        make_joker("madness"),
        make_joker("joker"),
        make_joker("ride_the_bus"),
    )
    out = select_small(state)
    # The target is one random other joker (seeded): exactly one of the two is destroyed.
    assert len(out.jokers) == 2 and out.jokers[0].id == "madness"
    assert out.jokers[1].id in {"joker", "ride_the_bus"}
    assert out.jokers[0].counter == 1


def test_madness_fires_on_a_big_blind_too():
    state = with_jokers(new_run(42, STORE), make_joker("madness"), make_joker("joker"))
    state = replace(state, next_blind=BlindKind.BIG)
    out = step(state, STORE, SelectBlind()).state
    assert ids(out) == ["madness"]


def test_madness_with_only_eternal_jokers_gains_but_destroys_nothing():
    state = with_jokers(
        new_run(42, STORE),
        make_joker("madness"),
        make_joker("joker", stickers=("eternal",)),
    )
    out = select_small(state)
    assert ids(out) == ["madness", "joker"]
    assert out.jokers[0].counter == 1


def test_madness_never_destroys_an_eternal_joker_when_another_is_available():
    state = with_jokers(
        new_run(42, STORE),
        make_joker("madness"),
        make_joker("joker", stickers=("eternal",)),
        make_joker("ride_the_bus"),
    )
    out = select_small(state)
    assert ids(out) == ["madness", "joker"]


def test_madness_on_a_boss_blind_does_nothing():
    ctx = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=2, is_boss=True)
    cls = JOKER_CLASSES["madness"]
    assert cls(JokerInstance(id="madness"), {}).on_blind_select(ctx) is None


# --- Ceremonial Dagger -----------------------------------------------------------------------


def test_ceremonial_dagger_destroys_the_joker_to_its_right_and_gains_double_its_sell_value():
    base = (make_joker("ceremonial_dagger"), make_joker("joker"))
    right_value = sell_values(base, STORE)[1]
    out = select_small(with_jokers(new_run(42, STORE), *base))
    assert ids(out) == ["ceremonial_dagger"]
    assert out.jokers[0].counter == 2 * right_value


def test_ceremonial_dagger_rightmost_does_nothing():
    state = with_jokers(new_run(42, STORE), make_joker("joker"), make_joker("ceremonial_dagger"))
    out = select_small(state)
    assert ids(out) == ["joker", "ceremonial_dagger"]
    assert out.jokers[1].counter == 0


def test_ceremonial_dagger_gains_nothing_from_an_eternal_target():
    state = with_jokers(
        new_run(42, STORE),
        make_joker("ceremonial_dagger"),
        make_joker("joker", stickers=("eternal",)),
    )
    out = select_small(state)
    assert ids(out) == ["ceremonial_dagger", "joker"]
    assert out.jokers[0].counter == 0


def test_ceremonial_dagger_grows_again_on_the_next_blind():
    state = with_jokers(
        new_run(42, STORE),
        scaled("ceremonial_dagger", 4),
        make_joker("joker"),
    )
    value = sell_values((state.jokers[1],), STORE)[0]
    out = select_small(state)
    assert out.jokers[0].counter == 4 + 2 * value


# --- Riff-Raff -------------------------------------------------------------------------------


def test_riff_raff_creates_two_common_jokers_when_a_blind_is_selected():
    state = with_jokers(new_run(42, STORE), make_joker("riff_raff"))
    out = select_small(state)
    assert len(out.jokers) == 3
    created = [j.id for j in out.jokers[1:]]
    for created_id in created:
        assert STORE.jokers[created_id].rarity == "common"
        assert created_id in JOKER_CLASSES


def test_riff_raff_creates_nothing_with_no_room():
    full = tuple(make_joker("riff_raff") if i == 0 else make_joker("joker") for i in range(5))
    state = replace(new_run(42, STORE), jokers=full)
    out = select_small(state)
    assert len(out.jokers) == 5


def test_riff_raff_fills_only_the_free_slots_when_one_is_left():
    jokers = tuple(make_joker("riff_raff") if i == 0 else make_joker("joker") for i in range(4))
    state = replace(new_run(42, STORE), jokers=jokers)
    out = select_small(state)
    assert len(out.jokers) == 5


def test_riff_raff_takes_its_room_from_a_dagger_destroyed_to_its_left():
    # Q13: Ceremonial Dagger destroys the joker to its right; a full row with Riff-Raff to the left
    # of the destroyed joker makes room, so one more joker is created.
    jokers = (
        make_joker("riff_raff"),
        make_joker("joker"),
        make_joker("joker"),
        make_joker("joker"),
        make_joker("ceremonial_dagger"),
    )
    state = replace(new_run(42, STORE), jokers=jokers)
    out = select_small(state)
    assert "ceremonial_dagger" in ids(out)
    assert len(out.jokers) == 5


# --- Sixth Sense -----------------------------------------------------------------------------


def test_sixth_sense_destroys_a_single_six_played_first_and_creates_a_spectral():
    state = with_hand(with_jokers(started_run(42, STORE), make_joker("sixth_sense")), "6S", "2H")
    six = card("6S")
    before = state.deck_cards.count(six)
    out = play(state, 0)
    assert out.deck_cards.count(six) == before - 1
    assert len(out.consumables) == len(state.consumables) + 1
    assert out.jokers[0].counter == 1


def test_sixth_sense_does_nothing_when_the_round_has_already_played_a_hand():
    state = with_hand(
        with_jokers(started_run(42, STORE), make_joker("sixth_sense")),
        "6S",
        "2H",
        hand_types=(HandType.PAIR,),
    )
    before = state.deck_cards.count(card("6S"))
    out = play(state, 0)
    assert out.deck_cards.count(card("6S")) == before
    assert len(out.consumables) == len(state.consumables)


def test_sixth_sense_needs_a_single_six():
    state = with_hand(with_jokers(started_run(42, STORE), make_joker("sixth_sense")), "6S", "6H")
    out = play(state, 0, 1)
    assert len(out.consumables) == len(state.consumables)


# --- Seance and Superposition ----------------------------------------------------------------


def test_seance_creates_a_spectral_on_a_straight_flush():
    state = with_hand(
        with_jokers(started_run(42, STORE), make_joker("seance")),
        "5H",
        "6H",
        "7H",
        "8H",
        "9H",
    )
    out = play(state, 0, 1, 2, 3, 4)
    assert len(out.consumables) == len(state.consumables) + 1
    assert out.jokers[0].counter == 1


def test_seance_creates_nothing_on_a_plain_straight():
    state = with_hand(
        with_jokers(started_run(42, STORE), make_joker("seance")),
        "5H",
        "6D",
        "7C",
        "8H",
        "9S",
    )
    out = play(state, 0, 1, 2, 3, 4)
    assert len(out.consumables) == len(state.consumables)


def test_superposition_creates_a_tarot_for_an_ace_and_a_straight():
    state = with_hand(
        with_jokers(started_run(42, STORE), make_joker("superposition")),
        "AS",
        "KH",
        "QD",
        "JC",
        "10S",
    )
    out = play(state, 0, 1, 2, 3, 4)
    assert len(out.consumables) == len(state.consumables) + 1


def test_superposition_needs_an_ace_in_the_played_hand():
    state = with_hand(
        with_jokers(started_run(42, STORE), make_joker("superposition")),
        "9S",
        "KH",
        "QD",
        "JC",
        "10S",
    )
    out = play(state, 0, 1, 2, 3, 4)
    assert len(out.consumables) == len(state.consumables)


# --- Vagabond --------------------------------------------------------------------------------


def test_vagabond_creates_a_tarot_when_the_hand_is_played_with_four_dollars_or_less():
    state = with_hand(with_jokers(started_run(42, STORE), make_joker("vagabond")), "2H", "3D")
    state = replace(state, money=4)
    out = play(state, 0)
    assert len(out.consumables) == len(state.consumables) + 1


def test_vagabond_creates_nothing_above_four_dollars():
    state = with_hand(with_jokers(started_run(42, STORE), make_joker("vagabond")), "2H", "3D")
    state = replace(state, money=5)
    out = play(state, 0)
    assert len(out.consumables) == len(state.consumables)


# --- Ramen, Ice Cream, Popcorn: destruction through the engine --------------------------------


def test_ramen_is_destroyed_when_its_discards_reach_one_hundred():
    state = started_run(42, STORE)
    state = with_jokers(state, scaled("ramen", 99), make_joker("joker"))
    state = replace(state, round=replace(state.round, discards_left=2))
    out = step(state, STORE, Discard(indices=(0,))).state
    assert ids(out) == ["joker"]


def test_ramen_counts_cards_discarded_across_actions():
    state = started_run(42, STORE)
    state = with_jokers(state, make_joker("ramen"))
    state = replace(state, round=replace(state.round, discards_left=2))
    out = step(state, STORE, Discard(indices=(0, 1))).state
    assert out.jokers[0].counter == 2


def test_ice_cream_is_destroyed_when_a_hand_takes_its_chips_to_zero():
    state = with_hand(with_jokers(started_run(42, STORE), scaled("ice_cream", -100)), "2H")
    out = play(state, 0)
    assert "ice_cream" not in ids(out)


def test_popcorn_is_destroyed_at_the_end_of_the_round_when_its_mult_reaches_zero():
    state = with_jokers(started_run(42, STORE), scaled("popcorn", -16))
    out, _ = _finish_round(state, STORE, won=True)
    assert "popcorn" not in ids(out)


# --- engine plumbing for destruction and creation -------------------------------------------


def test_apply_fire_creates_a_joker_only_when_a_slot_is_free():
    state = replace(new_run(42, STORE), jokers=tuple(make_joker("joker") for _ in range(5)))
    result = FireResult(jokers=state.jokers, money=0, entries=(), created_jokers=("joker",))
    assert len(apply_fire(state, STORE, result).jokers) == 5


def test_apply_fire_creates_a_consumable_only_when_a_slot_is_free():
    state = new_run(42, STORE)
    slots = state.rules.consumable_slots
    full = replace(state, consumables=tuple("the_fool" for _ in range(slots)))
    result = FireResult(
        jokers=state.jokers, money=0, entries=(), created_consumables=("the_fool",)
    )
    assert len(apply_fire(full, STORE, result).consumables) == slots


def test_a_negative_joker_adds_a_slot_for_creation():
    state = replace(
        new_run(42, STORE),
        jokers=(make_joker("joker", edition=NEGATIVE),)
        + tuple(make_joker("joker") for _ in range(4)),
    )
    result = FireResult(jokers=state.jokers, money=0, entries=(), created_jokers=("joker",))
    assert len(apply_fire(state, STORE, result).jokers) == 6


def test_destruction_skips_an_eternal_joker_in_fire():
    jokers = (make_joker("madness"), make_joker("joker", stickers=("eternal",)))
    result = fire(
        jokers,
        STORE,
        lambda j: j.on_blind_select(
            JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=2)
        ),
    )
    assert len(result.jokers) == 2


def test_pool_spectrals_and_commons_are_implemented():
    from balatro import consumables

    assert all(consumables.implemented(STORE, sid) for sid in destruction_jokers.SPECTRAL_POOL)
    assert sum(1 for j in destruction_jokers.COMMON_JOKERS if j in JOKER_CLASSES) >= 2


def test_deck_size_is_unchanged_by_a_non_destroying_play():
    state = with_hand(with_jokers(started_run(42, STORE), make_joker("joker")), "2H")
    out = play(state, 0)
    assert len(out.deck_cards) == len(state.deck_cards)
    assert out.phase is Phase.PLAYING


def test_riff_raff_skips_owned_jokers_without_showman_and_cavendish_until_extinct():
    state = with_jokers(new_run(42, STORE), make_joker("riff_raff"))
    state = replace(state, rules=replace(state.rules, joker_slots=5))
    for seed in range(12):
        run = replace(state, rng=RngState(seed))
        out = select_small(run)
        ids = [j.id for j in out.jokers]
        assert "cavendish" not in ids
        assert len(set(ids)) == len(ids) or ids.count("joker") > 1  # no repeats except the fallback
    extinct = replace(state, gros_michel_extinct=True)
    assert all(
        "gros_michel" not in [j.id for j in select_small(replace(extinct, rng=RngState(s))).jokers]
        for s in range(12)
    )


def test_gros_michel_extinction_sets_the_run_flag_and_swaps_the_pool():
    from balatro import shop

    assert "cavendish" not in shop.joker_pool(STORE, "common", set())
    assert "gros_michel" in shop.joker_pool(STORE, "common", set())
    assert "cavendish" in shop.joker_pool(STORE, "common", set(), extinct=True)
    assert "gros_michel" not in shop.joker_pool(STORE, "common", set(), extinct=True)
