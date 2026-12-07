"""Jokers that change cards or the deck (M4 family 11 and the card parts of family 9): Hiker's
permanent chips, Midas Mask's Gold, DNA's copy, Marble Joker's Stone card and Certificate's card.
Named test_joker_card_changes.py because tests/test_joker_cards.py belongs to the per-card
jokers."""
from __future__ import annotations

from dataclasses import replace

from balatro.actions import PlayCards, SelectBlind
from balatro.cards import Card, replace_first
from balatro.content.loader import load_content
from balatro.engine import new_run, step
from balatro.enums import HandType, Rank, Suit
from balatro.hands import EvalRules, evaluate
from balatro.joker_classes.random_jokers import SEAL_IDS
from balatro.jokers import JokerContext, bind_jokers, make_joker
from balatro.scoring import HandLevel, score_hand
from tests.helpers import card, cards, started_run

STORE = load_content()


def _play_with(seed: int, joker_ids: tuple[str, ...], hand: list[Card], play: tuple[int, ...]):  # type: ignore[no-untyped-def]
    state = started_run(seed, STORE)
    state = replace(state, jokers=tuple(make_joker(j) for j in joker_ids))
    assert state.round is not None
    state = replace(state, round=replace(state.round, hand=tuple(hand)))
    return step(state, STORE, PlayCards(play)).state


def _in_deck(state, rank: Rank, suit: Suit) -> list[Card]:  # type: ignore[no-untyped-def]
    return [c for c in state.deck_cards if c.rank is rank and c.suit is suit]


def test_replace_first_changes_one_copy_only() -> None:
    plain = card("KH")
    deck = (plain, card("KH"), card("2C"))
    gold = replace(plain, enhancement="gold")
    out = replace_first(deck, plain, gold)
    assert out[0] == gold
    assert out[1] == plain
    assert out[2] == deck[2]


def test_replace_first_ignores_round_only_flags() -> None:
    deck = (card("KH"),)
    old = replace(card("KH"), debuffed=True)
    out = replace_first(deck, old, replace(card("KH"), enhancement="gold"))
    assert out[0].enhancement == "gold"


def test_hiker_adds_five_permanent_chips_to_each_scored_card() -> None:
    state = _play_with(3, ("hiker",), cards("8H", "2C", "3C", "4C", "5C", "6C", "9C", "10C"), (0,))
    (eight,) = _in_deck(state, Rank.EIGHT, Suit.HEARTS)
    assert eight.bonus_chips == 5
    assert eight.chips() == 8 + 5
    assert all(c.bonus_chips == 0 for c in state.deck_cards if c is not eight)


def test_hiker_bonus_is_kept_for_the_next_round() -> None:
    state = _play_with(3, ("hiker",), cards("8H", "2C", "3C", "4C", "5C", "6C", "9C", "10C"), (0,))
    # The card returns to the deck for the next round (the run's deck keeps the bonus).
    assert _in_deck(state, Rank.EIGHT, Suit.HEARTS)[0].bonus_chips == 5


def test_hiker_breakdown_reports_the_card_change() -> None:
    eight = card("8H")
    hand = evaluate((eight,), EvalRules())
    levels = {HandType.HIGH_CARD: HandLevel(level=1, chips=5, mult=1)}
    base = JokerContext(hands_left=3, discards_left=3, ante=1, joker_count=1)
    jokers = bind_jokers((make_joker("hiker"),), STORE)
    breakdown = score_hand((eight,), hand, levels, jokers, base, STORE)
    assert breakdown.card_changes == ((0, replace(eight, bonus_chips=5)),)


def test_midas_mask_turns_played_face_cards_gold_and_leaves_others() -> None:
    hand = cards("KH", "2C", "3C", "4C", "5C", "6C", "9C", "10C")
    state = _play_with(5, ("midas_mask",), hand, (0, 1))
    (king,) = _in_deck(state, Rank.KING, Suit.HEARTS)
    assert king.enhancement == "gold"
    (two,) = _in_deck(state, Rank.TWO, Suit.CLUBS)
    assert two.enhancement is None


def test_dna_copies_a_lone_first_hand_card_and_draws_it_into_hand() -> None:
    state = _play_with(8, ("dna",), [card("2H")], (0,))
    assert len(_in_deck(state, Rank.TWO, Suit.HEARTS)) == 2  # the original and the copy
    assert state.round is not None
    assert state.round.hand[0] == card("2H")  # the copy is drawn first


def test_dna_does_nothing_when_more_than_one_card_is_played() -> None:
    state = _play_with(8, ("dna",), cards("2H", "3H"), (0, 1))
    assert len(_in_deck(state, Rank.TWO, Suit.HEARTS)) == 1


def test_dna_only_works_on_the_first_hand_of_the_round() -> None:
    state = _play_with(8, ("dna",), [card("2H"), card("3C")], (0,))
    # A second play in the same round: put a lone card back in hand and play it.
    assert state.round is not None
    second = replace(state, round=replace(state.round, hand=(card("4S"),)))
    after = step(second, STORE, PlayCards((0,))).state
    assert len(_in_deck(after, Rank.FOUR, Suit.SPADES)) == 1


def test_marble_joker_adds_one_stone_card_when_the_blind_is_selected() -> None:
    before = new_run(9, STORE)
    state = replace(before, jokers=(make_joker("marble_joker"),))
    after = step(state, STORE, SelectBlind()).state
    stones = [c for c in after.deck_cards if c.is_stone()]
    assert len(stones) == 1
    assert len(after.deck_cards) == len(before.deck_cards) + 1
    assert after.round is not None
    assert sum(1 for c in after.round.deck.cards if c.is_stone()) == 1


def test_marble_joker_stone_card_is_the_same_for_the_same_seed() -> None:
    state = replace(new_run(9, STORE), jokers=(make_joker("marble_joker"),))
    a = step(state, STORE, SelectBlind()).state
    b = step(state, STORE, SelectBlind()).state
    assert a == b


def test_certificate_adds_a_card_with_a_seal_to_the_hand_and_the_deck() -> None:
    state = replace(new_run(10, STORE), jokers=(make_joker("certificate"),))
    before_deck = len(new_run(10, STORE).deck_cards)
    after = step(state, STORE, SelectBlind()).state
    assert after.round is not None
    assert len(after.round.hand) == 9  # hand size 8 plus the certificate card
    assert len(after.deck_cards) == before_deck + 1
    added = after.round.hand[-1]
    assert added.seal in SEAL_IDS
    assert added in after.deck_cards


def test_certificate_card_is_not_added_to_the_draw_pile() -> None:
    state = replace(new_run(10, STORE), jokers=(make_joker("certificate"),))
    after = step(state, STORE, SelectBlind()).state
    assert after.round is not None
    # The draw pile plus the hand covers the deck, with the certificate card counted once.
    assert len(after.round.deck) + len(after.round.hand) == len(after.deck_cards)
