from __future__ import annotations

from typing import ClassVar

from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import initial_hand_levels
from balatro.enums import HandType
from balatro.hands import evaluate
from balatro.jokers import Effect, JokerBase, JokerContext, PlainJoker
from balatro.scoring import score_hand
from tests.helpers import card, cards

STORE = load_content()
CTX = JokerContext(hands_left=3, discards_left=3, ante=1, joker_count=0)


class _Times(JokerBase):
    """Test joker: x2 mult."""

    id: ClassVar[str] = "test_x2"

    def on_independent(self, ctx, played, scoring_cards):  # type: ignore[no-untyped-def]
        return Effect(x_mult=2.0)


def _score(played: list[Card], jokers=()):  # type: ignore[no-untyped-def]
    hand = evaluate(played)
    return score_hand(played, hand, initial_hand_levels(STORE), list(jokers), CTX, STORE)


def test_pair_of_fives_base_plus_cards():
    # Pair level 1: 10 chips, 2 mult. Two 5s add 10 chips. 20 * 2 = 40.
    result = _score(cards("5S", "5H"))
    assert result.hand_type is HandType.PAIR
    assert (result.chips, result.mult, result.total) == (20, 2, 40)


def test_non_scoring_cards_add_nothing():
    result = _score(cards("5S", "9H", "5C", "2D", "KS"))
    assert result.total == 40  # only the pair of 5s scores


def test_plain_joker_adds_mult_after_cards():
    result = _score(cards("5S", "5H"), [PlainJoker()])
    assert (result.chips, result.mult, result.total) == (20, 6, 120)
    assert result.steps[-1].source == "joker:joker"


def test_bonus_enhancement_adds_chips_on_its_card():
    played = [card("5S", enhancement="bonus"), card("5H")]
    result = _score(played)
    assert result.chips == 10 + 5 + 30 + 5
    assert result.steps[1].source == "card:0"
    assert result.steps[2].source == "card:0:enhancement:bonus"


def test_card_order_matters_with_multiplicative_effects():
    mult_card = card("5S", enhancement="mult")  # +4 mult
    poly_card = card("5H", edition="polychrome")  # x1.5 mult
    # Mult card first: (2 + 4) * 1.5 = 9. Polychrome first: (2 * 1.5) + 4 = 7.
    first = _score([mult_card, poly_card])
    second = _score([poly_card, mult_card])
    assert first.mult == 9
    assert second.mult == 7
    assert first.total == 20 * 9
    assert second.total == 20 * 7


def test_joker_order_matters_for_x_mult():
    # Test joker x2 then +4 mult: (2 * 2) + 4 = 8. Reversed: (2 + 4) * 2 = 12.
    x2_then_plus = _score(cards("5S", "5H"), [_Times(), PlainJoker()])
    plus_then_x2 = _score(cards("5S", "5H"), [PlainJoker(), _Times()])
    assert x2_then_plus.mult == 8
    assert plus_then_x2.mult == 12


def test_debuffed_card_scores_no_chips_or_effects():
    played = [card("5S", enhancement="bonus", debuffed=True), card("5H")]
    result = _score(played)
    assert result.chips == 10 + 5  # base chips + the undebuffed 5 only
