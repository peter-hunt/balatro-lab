"""Rules confirmed in docs/mechanism_questions.md and recorded in design.md section 13."""
from __future__ import annotations

from typing import ClassVar

from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import initial_hand_levels
from balatro.enums import HandType, Suit
from balatro.hands import EvalRules, evaluate
from balatro.jokers import JokerBase, JokerContext
from balatro.scoring import score_hand
from tests.helpers import card, cards

STORE = load_content()
CTX = JokerContext(hands_left=3, discards_left=3, ante=1, joker_count=0)


class _HangingChadLike(JokerBase):
    """Test joker: the first scoring card retriggers twice. Not a real joker."""

    id: ClassVar[str] = "test_chad"

    def retriggers(self, ctx, c, played, scoring_cards):  # type: ignore[no-untyped-def]
        return 2 if scoring_cards and c is scoring_cards[0] else 0


def _score(played: list[Card], jokers=()):  # type: ignore[no-untyped-def]
    hand = evaluate(played)
    return score_hand(played, hand, initial_hand_levels(STORE), list(jokers), CTX, STORE)


# Stone cards


def test_stone_card_forms_no_pair_but_always_scores():
    played = [card("5S", enhancement="stone"), card("9H"), card("9C")]
    hand = evaluate(played)
    # The pair of 9s forms the hand; the Stone card (index 0) still scores.
    assert hand.hand_type is HandType.PAIR
    assert hand.scoring_indices == (0, 1, 2)


def test_stone_cards_alone_are_high_card_and_score():
    played = [card("AS", enhancement="stone"), card("KS", enhancement="stone")]
    hand = evaluate(played)
    assert hand.hand_type is HandType.HIGH_CARD
    assert hand.scoring_indices == (0, 1)


def test_stone_card_does_not_complete_a_flush():
    # Four spades plus a Stone card whose hidden suit is spades: not a flush (needs 5 real cards).
    played = cards("2S", "4S", "6S", "8S") + [card("KS", enhancement="stone")]
    assert evaluate(played).hand_type is not HandType.FLUSH


def test_stone_card_has_no_rank_chips():
    assert card("AS", enhancement="stone").chips() == 0
    assert card("AS").chips() == 11


def test_stone_card_keeps_hidden_rank_and_suit():
    stone = card("KH", enhancement="stone")
    assert stone.rank.name == "KING" and stone.suit is Suit.HEARTS


# Wild cards


def test_wild_card_completes_a_flush():
    played = [card("2H"), card("4H"), card("6H"), card("8H"), card("KS", enhancement="wild")]
    hand = evaluate(played)
    assert hand.hand_type is HandType.FLUSH
    assert hand.scoring_indices == (0, 1, 2, 3, 4)


FOUR_FINGERS = EvalRules(min_straight_len=4, min_flush_len=4)


def test_four_fingers_flush_of_four_with_off_suit_card():
    # Four hearts form the flush; the spade is not part of it.
    played = cards("2H", "4H", "6H", "8H", "KS")
    result = evaluate(played, FOUR_FINGERS)
    assert result.hand_type is HandType.FLUSH
    assert result.scoring_indices == (0, 1, 2, 3)


def test_all_wild_cards_form_a_flush():
    played = [card(t, enhancement="wild") for t in ("2H", "4S", "6C", "8D", "KS")]
    assert evaluate(played).hand_type is HandType.FLUSH


def test_four_fingers_flush_and_straight_from_different_cards_is_straight_flush():
    # Four hearts form the flush; 5-6-7-8 forms the straight. Both are present, so this counts.
    played = cards("5H", "6H", "7H", "8H", "KS")
    result = evaluate(played, FOUR_FINGERS)
    assert result.hand_type is HandType.STRAIGHT_FLUSH
    assert result.scoring_indices == (0, 1, 2, 3)


def test_duplicate_rank_inside_a_four_card_straight_also_scores():
    # 2-3-4-5 is the straight; the second 2 is part of the run's ranks, so it scores too.
    played = cards("2S", "2H", "3C", "4D", "5S")
    result = evaluate(played, FOUR_FINGERS)
    assert result.hand_type is HandType.STRAIGHT
    assert result.scoring_indices == (0, 1, 2, 3, 4)


def test_fifth_card_outside_the_hand_does_not_score():
    # Four-card straight 3-4-5-6; the King is not in the run and does not score.
    played = cards("3S", "4H", "5C", "6D", "KS")
    result = evaluate(played, FOUR_FINGERS)
    assert result.hand_type is HandType.STRAIGHT
    assert result.scoring_indices == (0, 1, 2, 3)


def test_flush_and_straight_from_different_fours_scores_all_five():
    played = cards("5H", "6H", "7H", "8H", "KS")
    played2 = cards("5H", "6H", "7H", "8S", "8H")  # flush of 4 hearts, straight 5-8 via both 8s
    assert evaluate(played, FOUR_FINGERS).scoring_indices == (0, 1, 2, 3)
    assert evaluate(played2, FOUR_FINGERS).scoring_indices == (0, 1, 2, 3, 4)


def test_wild_card_completes_a_straight_flush():
    played = [card("5H"), card("6H"), card("7H"), card("8H"), card("9S", enhancement="wild")]
    assert evaluate(played).hand_type is HandType.STRAIGHT_FLUSH


def test_wild_counts_as_every_suit_for_suit_checks():
    wild = card("2C", enhancement="wild")
    assert all(wild.counts_as_suit(s) for s in Suit)
    assert not card("2C").counts_as_suit(Suit.HEARTS)


# Retriggers


def test_red_seal_repeats_the_card_once():
    # Pair level: 10 chips, 2 mult. The red-sealed 5 scores twice (10 chips), the other 5 once:
    # 10 + 10 + 5 = 25 chips, 25 * 2 = 50.
    result = _score([card("5S", seal="red"), card("5H")])
    assert (result.chips, result.mult, result.total) == (25, 2, 50)
    assert any(step.source == "retrigger1:card:0" for step in result.steps)


def test_retriggers_from_seal_and_joker_add():
    # Red Seal (1) + Hanging Chad-like (2) on the first scoring card = 4 scorings in total.
    # 10 base + 4 * 5 + 5 = 35 chips, 2 mult -> 70.
    result = _score([card("5S", seal="red"), card("5H")], [_HangingChadLike()])
    assert (result.chips, result.total) == (35, 70)
    assert sum(s.source.endswith("card:0") for s in result.steps) == 4


def test_gold_seal_pays_per_scoring_play():
    result = _score([card("5S", seal="gold"), card("5H")])
    assert result.money == 3


def test_gold_seal_is_repeated_by_retriggers():
    result = _score([card("5S", seal="gold"), card("5H")], [_HangingChadLike()])
    assert result.money == 9  # 3 scorings of the card: 1 + 2 retriggers
