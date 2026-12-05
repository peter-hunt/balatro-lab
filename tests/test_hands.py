from __future__ import annotations

import pytest

from balatro.enums import HandType
from balatro.hands import EvalRules, evaluate
from tests.helpers import cards

FOUR = EvalRules(min_straight_len=4, min_flush_len=4)
SHORTCUT = EvalRules(shortcut=True)
BOTH = EvalRules(min_straight_len=4, min_flush_len=4, shortcut=True)


@pytest.mark.parametrize(
    "hand, expected",
    [
        (["10S"], HandType.HIGH_CARD),
        (["5S", "5H"], HandType.PAIR),
        (["5S", "5H", "9C", "9D", "KS"], HandType.TWO_PAIR),
        (["5S", "5H", "5C", "2D", "KS"], HandType.THREE_OF_A_KIND),
        (["5S", "5H", "5C", "9D", "9S"], HandType.FULL_HOUSE),
        (["5S", "5H", "5C", "5D", "KS"], HandType.FOUR_OF_A_KIND),
        (["5S", "5H", "5C", "5D", "5S"], HandType.FIVE_OF_A_KIND),
        (["2S", "3H", "4C", "5D", "6S"], HandType.STRAIGHT),
        (["AS", "2H", "3C", "4D", "5S"], HandType.STRAIGHT),  # Ace low
        (["10S", "JH", "QC", "KD", "AS"], HandType.STRAIGHT),  # Ace high
        (["2S", "4H", "5C", "6D", "3S"], HandType.STRAIGHT),
        (["KS", "AH", "2C", "3D", "4S"], HandType.HIGH_CARD),  # no wrap-around
        (["2S", "5S", "9S", "JS", "KS"], HandType.FLUSH),
        (["2S", "3S", "4S", "5S", "6S"], HandType.STRAIGHT_FLUSH),
        (["5S", "5H", "5C", "2S", "2H"], HandType.FULL_HOUSE),
        (["5S", "5S", "5S", "2S", "2S"], HandType.FLUSH_HOUSE),
        (["5S", "5H", "5C", "5D", "5S"], HandType.FIVE_OF_A_KIND),
    ],
)
def test_hand_types(hand, expected):
    assert evaluate(cards(*hand)).hand_type is expected


def test_flush_house_and_flush_five_outrank_their_parts():
    assert evaluate(cards("5S", "5S", "5S", "2S", "2S")).hand_type is HandType.FLUSH_HOUSE
    assert evaluate(cards("7H", "7H", "7H", "7H", "7H")).hand_type is HandType.FLUSH_FIVE


def test_flush_scores_all_five():
    result = evaluate(cards("2S", "5S", "9S", "JS", "KS"))
    assert result.scoring_indices == (0, 1, 2, 3, 4)


def test_pair_scores_only_the_pair():
    result = evaluate(cards("5S", "9H", "5C", "2D", "KS"))
    assert result.hand_type is HandType.PAIR
    assert result.scoring_indices == (0, 2)


def test_high_card_scores_highest_card():
    result = evaluate(cards("2S", "9H", "4C", "KD", "7S"))
    assert result.scoring_indices == (3,)


def test_four_fingers_flush_leaves_fifth_card_out():
    result = evaluate(cards("2S", "5S", "9S", "JS", "KH"), FOUR)
    assert result.hand_type is HandType.FLUSH
    assert result.scoring_indices == (0, 1, 2, 3)


def test_without_four_fingers_four_flush_is_not_a_flush():
    assert evaluate(cards("2S", "5S", "9S", "JS", "KH")).hand_type is HandType.HIGH_CARD


def test_four_fingers_straight_of_four():
    result = evaluate(cards("2S", "3H", "4C", "5D", "9S"), FOUR)
    assert result.hand_type is HandType.STRAIGHT
    assert result.scoring_indices == (0, 1, 2, 3)


def test_shortcut_allows_one_rank_gap():
    hand = cards("2S", "4H", "5C", "7D", "8S")
    assert evaluate(hand).hand_type is HandType.HIGH_CARD
    assert evaluate(hand, SHORTCUT).hand_type is HandType.STRAIGHT


def test_four_fingers_with_shortcut():
    hand = cards("2S", "4H", "5C", "7D", "KS")
    assert evaluate(hand, BOTH).hand_type is HandType.STRAIGHT
    assert evaluate(hand, FOUR).hand_type is HandType.HIGH_CARD


def test_shortcut_gap_of_two_ranks_is_not_allowed():
    assert evaluate(cards("2S", "5H", "6C", "7D", "8S"), SHORTCUT).hand_type is HandType.HIGH_CARD


def test_straight_flush_with_shortcut_needs_one_suit():
    result = evaluate(cards("2S", "4S", "5S", "7S", "8S"), SHORTCUT)
    assert result.hand_type is HandType.STRAIGHT_FLUSH
    mixed = evaluate(cards("2S", "4S", "5S", "7H", "8S"), SHORTCUT)
    assert mixed.hand_type is HandType.STRAIGHT


def test_smeared_suit_groups_merge_for_flush():
    from balatro.enums import Suit

    smeared = EvalRules(suit_groups=(frozenset({Suit.HEARTS, Suit.DIAMONDS}),))
    assert evaluate(cards("2H", "5D", "9H", "JD", "KH"), smeared).hand_type is HandType.FLUSH


def test_rejects_bad_sizes():
    with pytest.raises(ValueError):
        evaluate([])
    with pytest.raises(ValueError):
        evaluate(cards("2S", "3S", "4S", "5S", "6S", "7S"))
