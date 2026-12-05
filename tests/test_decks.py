"""Decks from data/decks.yaml: the starting rules, starting items, card composition, and the
Plasma and Green effects. Numbers are the base game's: 4 hands, 3 discards, hand size 8,
5 joker slots, 2 consumable slots, $4."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest

from balatro.actions import PlayCards
from balatro.cards import Deck
from balatro.content.loader import load_bundle, load_content, validate
from balatro.decks import apply_deck_rules, build_deck_cards
from balatro.engine import initial_hand_levels, step
from balatro.enums import Phase, Rank, Suit
from balatro.hands import evaluate
from balatro.jokers import JokerContext
from balatro.rng import RngState
from balatro.scoring import score_hand
from balatro.state import RunRules
from tests.helpers import card, started_run

STORE = load_content()
CTX = JokerContext(hands_left=3, discards_left=3, ante=1, joker_count=0)
FACE = {Rank.JACK, Rank.QUEEN, Rank.KING}


def test_fifteen_decks_in_source_order():
    assert list(STORE.decks) == [
        "red", "blue", "yellow", "green", "black",
        "magic", "nebula", "ghost", "abandoned", "checkered",
        "zodiac", "painted", "anaglyph", "plasma", "erratic",
    ]  # fmt: skip


def test_only_red_is_unlocked_from_start():
    assert [d.id for d in STORE.decks.values() if d.unlock == "start"] == ["red"]


def test_stake_unlocks_name_the_decks_they_should():
    unlocked = {s.unlocks_deck for s in STORE.stakes.values() if s.unlocks_deck}
    expected = {"Zodiac Deck", "Painted Deck", "Anaglyph Deck", "Plasma Deck", "Erratic Deck"}
    assert unlocked == expected


def test_stake_naming_a_missing_deck_is_an_error():
    bundle = load_bundle()
    stakes = dict(bundle.stakes)
    stakes["red"] = replace(stakes["red"], unlocks_deck="Nope Deck")
    report = validate(replace(bundle, stakes=stakes))
    assert any("Nope Deck" in e for e in report.errors)


def test_every_deck_effect_is_implemented_so_no_deck_warnings():
    # Ghost (shop spectrals) and Anaglyph (Double Tag per boss) are implemented in M7.
    report = validate(load_bundle())
    assert report.ok
    assert not any("decks:" in w for w in report.warnings)


@pytest.mark.parametrize(
    ("deck", "field", "expected"),
    [
        ("red", "discards_per_round", 4),
        ("blue", "hands_per_round", 5),
        ("yellow", "starting_money", 14),
        ("green", "discards_per_round", 3),
        ("black", "joker_slots", 6),
        ("black", "hands_per_round", 3),
        ("magic", "consumable_slots", 2),
        ("nebula", "consumable_slots", 1),
        ("painted", "hand_size", 10),
        ("painted", "joker_slots", 4),
        ("plasma", "blind_size_mult", 2.0),
        ("green", "hand_end_money", 2),
        ("green", "discard_end_money", 1),
    ],
)
def test_deck_changes_the_starting_rules(deck, field, expected):
    rules = apply_deck_rules(RunRules.from_content(STORE.rules), STORE.decks[deck])
    assert getattr(rules, field) == expected


def test_a_deck_that_leaves_no_hands_is_rejected():
    deck = replace(STORE.decks["blue"], hands_delta=-4)
    with pytest.raises(ValueError, match="no hands"):
        apply_deck_rules(RunRules.from_content(STORE.rules), deck)


def test_too_many_starting_consumables_for_the_slots_is_rejected():
    deck = replace(STORE.decks["magic"], consumable_slots_delta=-1)
    with pytest.raises(ValueError, match="consumables"):
        apply_deck_rules(RunRules.from_content(STORE.rules), deck)


def test_unknown_deck_is_an_error():
    with pytest.raises(KeyError):
        started_run(1, STORE, deck="nope")


def test_default_run_uses_base_rules_and_the_standard_deck():
    state = started_run(42, STORE)
    assert state.deck_id is None
    assert state.rules.discards_per_round == 3
    assert state.deck_cards == Deck.standard().cards
    assert state.consumables == () and state.vouchers == frozenset()


def test_red_deck_adds_one_discard_and_keeps_the_standard_cards():
    state = started_run(42, STORE, deck="red")
    assert state.deck_id == "red"
    assert state.rules.discards_per_round == 4
    assert state.deck_cards == Deck.standard().cards


def test_magic_starts_with_two_fools_and_the_crystal_ball():
    state = started_run(1, STORE, deck="magic")
    assert state.consumables == ("the_fool", "the_fool")
    assert state.vouchers == frozenset({"crystal_ball"})


def test_ghost_starts_with_a_hex():
    assert started_run(1, STORE, deck="ghost").consumables == ("hex",)


def test_zodiac_starts_with_three_merchant_vouchers():
    state = started_run(1, STORE, deck="zodiac")
    assert state.vouchers == frozenset({"tarot_merchant", "planet_merchant", "overstock"})


def test_abandoned_has_no_face_cards_in_the_run():
    cards, _ = build_deck_cards(STORE.decks["abandoned"], RngState.from_seed(1))
    assert len(cards) == 40
    assert not any(c.rank in FACE for c in cards)
    assert len(started_run(1, STORE, deck="abandoned").deck_cards) == 40


def test_checkered_has_26_spades_and_26_hearts():
    cards = started_run(1, STORE, deck="checkered").deck_cards
    assert Counter(c.suit for c in cards) == {Suit.SPADES: 26, Suit.HEARTS: 26}


def test_erratic_randomizes_every_card_from_its_seed():
    deck = STORE.decks["erratic"]
    a, _ = build_deck_cards(deck, RngState.from_seed(5))
    b, _ = build_deck_cards(deck, RngState.from_seed(5))
    c, _ = build_deck_cards(deck, RngState.from_seed(6))
    assert len(a) == 52
    assert a == b
    assert a != c
    assert a != Deck.standard().cards


def test_a_round_draws_from_the_runs_own_cards():
    state = started_run(7, STORE, deck="abandoned")
    r = state.round
    assert len(r.hand) + len(r.deck) == 40
    assert set(r.hand) | set(r.deck.cards) == set(state.deck_cards)


def test_plasma_doubles_every_blind():
    state = started_run(1, STORE, deck="plasma")
    assert state.round.blind.target_chips == 600  # small blind, 300 base


def test_plasma_averages_chips_and_mult_before_the_product():
    played = [card("AS"), card("AH")]
    hand = evaluate(played)
    levels = initial_hand_levels(STORE)
    plain = score_hand(played, hand, levels, [], CTX, STORE)
    balanced = score_hand(played, hand, levels, [], CTX, STORE, balance_chips_mult=True)
    # Pair of aces: 10 + 22 chips, 2 mult. Balanced: both (32 + 2) / 2 = 17.
    assert plain.total == 64
    assert balanced.total == 289
    assert balanced.steps[-1].source == "deck:plasma_balance"


def test_green_pays_for_unused_hands_and_discards_at_round_end():
    state = started_run(1, STORE, deck="green")
    r = state.round
    state = replace(state, round=replace(r, chips_scored=r.blind.target_chips - 1))
    result = step(state, STORE, PlayCards((0,)))
    assert result.state.phase is Phase.SHOP
    # Playing one card leaves 3 hands and 3 discards: 3 * $2 + 3 * $1, plus the $3 Small Blind
    # reward. Green Deck earns no interest, and $4 would earn none anyway.
    assert result.state.money == 4 + 9 + 3


def test_base_deck_pays_the_blind_reward_and_a_dollar_per_unused_hand():
    state = started_run(1, STORE)
    r = state.round
    state = replace(state, round=replace(r, chips_scored=r.blind.target_chips - 1))
    result = step(state, STORE, PlayCards((0,)))
    # Small Blind $3 and 3 unused hands at $1 each. Only the $4 held before the cash out earns
    # interest, and $4 is under $5, so there is none.
    assert result.state.money == 4 + 3 + 3
