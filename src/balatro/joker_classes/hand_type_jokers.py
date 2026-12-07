"""Joker classes for M4 family 2: bonuses for the hand type played (Jolly Joker and friends, The
Duo and friends, Card Sharp, Supernova, Flower Pot, Seeing Double). Registered with
@register_joker.
"""
from __future__ import annotations

from typing import ClassVar

from balatro.cards import Card
from balatro.enums import HandType, Suit
from balatro.joker_classes.common import is_suit
from balatro.jokers import Effect, JokerBase, JokerContext, register_joker

# --- family 2: hand-type bonuses ------------------------------------------------------------


class _ContainsHand(JokerBase):
    """Bonus while the played hand contains `hand` (a Pair in a Full House counts). EFFECT is
    the bonus, with its numbers written beside the subclass's text."""

    hand: ClassVar[HandType]
    EFFECT: ClassVar[Effect]

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if self.hand in ctx.contained:
            return self.EFFECT
        return None


@register_joker
class JollyJoker(_ContainsHand):
    """Jolly Joker: +8 Mult if played hand contains a Pair."""

    id: ClassVar[str] = "jolly_joker"
    hand = HandType.PAIR
    EFFECT = Effect(mult=8)


@register_joker
class ZanyJoker(_ContainsHand):
    """Zany Joker: +12 Mult if played hand contains a Three of a Kind."""

    id: ClassVar[str] = "zany_joker"
    hand = HandType.THREE_OF_A_KIND
    EFFECT = Effect(mult=12)


@register_joker
class MadJoker(_ContainsHand):
    """Mad Joker: +10 Mult if played hand contains a Two Pair."""

    id: ClassVar[str] = "mad_joker"
    hand = HandType.TWO_PAIR
    EFFECT = Effect(mult=10)


@register_joker
class CrazyJoker(_ContainsHand):
    """Crazy Joker: +12 Mult if played hand contains a Straight."""

    id: ClassVar[str] = "crazy_joker"
    hand = HandType.STRAIGHT
    EFFECT = Effect(mult=12)


@register_joker
class DrollJoker(_ContainsHand):
    """Droll Joker: +10 Mult if played hand contains a Flush."""

    id: ClassVar[str] = "droll_joker"
    hand = HandType.FLUSH
    EFFECT = Effect(mult=10)


@register_joker
class SlyJoker(_ContainsHand):
    """Sly Joker: +50 Chips if played hand contains a Pair."""

    id: ClassVar[str] = "sly_joker"
    hand = HandType.PAIR
    EFFECT = Effect(chips=50)


@register_joker
class WilyJoker(_ContainsHand):
    """Wily Joker: +100 Chips if played hand contains a Three of a Kind."""

    id: ClassVar[str] = "wily_joker"
    hand = HandType.THREE_OF_A_KIND
    EFFECT = Effect(chips=100)


@register_joker
class CleverJoker(_ContainsHand):
    """Clever Joker: +80 Chips if played hand contains a Two Pair."""

    id: ClassVar[str] = "clever_joker"
    hand = HandType.TWO_PAIR
    EFFECT = Effect(chips=80)


@register_joker
class DeviousJoker(_ContainsHand):
    """Devious Joker: +100 Chips if played hand contains a Straight."""

    id: ClassVar[str] = "devious_joker"
    hand = HandType.STRAIGHT
    EFFECT = Effect(chips=100)


@register_joker
class CraftyJoker(_ContainsHand):
    """Crafty Joker: +80 Chips if played hand contains a Flush."""

    id: ClassVar[str] = "crafty_joker"
    hand = HandType.FLUSH
    EFFECT = Effect(chips=80)


@register_joker
class TheDuo(_ContainsHand):
    """The Duo: X2 Mult if played hand contains a Pair."""

    id: ClassVar[str] = "the_duo"
    hand = HandType.PAIR
    EFFECT = Effect(x_mult=2)


@register_joker
class TheTrio(_ContainsHand):
    """The Trio: X3 Mult if played hand contains a Three of a Kind."""

    id: ClassVar[str] = "the_trio"
    hand = HandType.THREE_OF_A_KIND
    EFFECT = Effect(x_mult=3)


@register_joker
class TheFamily(_ContainsHand):
    """The Family: X4 Mult if played hand contains a Four of a Kind."""

    id: ClassVar[str] = "the_family"
    hand = HandType.FOUR_OF_A_KIND
    EFFECT = Effect(x_mult=4)


@register_joker
class TheOrder(_ContainsHand):
    """The Order: X3 Mult if played hand contains a Straight."""

    id: ClassVar[str] = "the_order"
    hand = HandType.STRAIGHT
    EFFECT = Effect(x_mult=3)


@register_joker
class TheTribe(_ContainsHand):
    """The Tribe: X2 Mult if played hand contains a Flush."""

    id: ClassVar[str] = "the_tribe"
    hand = HandType.FLUSH
    EFFECT = Effect(x_mult=2)


@register_joker
class CardSharp(JokerBase):
    """Card Sharp: X3 Mult if played poker hand has already been played this round."""

    id: ClassVar[str] = "card_sharp"
    X_MULT: ClassVar[float] = 3  # "X3 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.hand_type is not None and ctx.hand_type in ctx.round_hand_types:
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class Supernova(JokerBase):
    """Supernova: adds the number of times the poker hand has been played this run to Mult.
    The count includes the hand being played (ctx.hand_counts is set by the engine)."""

    id: ClassVar[str] = "supernova"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.hand_type is None:
            return None
        count = ctx.hand_counts.get(ctx.hand_type, 0)
        if count:
            return Effect(mult=count)
        return None


@register_joker
class FlowerPot(JokerBase):
    """Flower Pot: X3 Mult if poker hand contains a Diamond card, Club card, Heart card, and
    Spade card. Counted over the scoring cards; a Wild card counts as each suit."""

    id: ClassVar[str] = "flower_pot"
    X_MULT: ClassVar[float] = 3  # "X3 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if all(any(is_suit(ctx, card, suit) for card in scoring_cards) for suit in Suit):
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class SeeingDouble(JokerBase):
    """Seeing Double: X2 Mult if played hand has a scoring Club card and a scoring card of any
    other suit. A Wild card can be the other suit; a Smeared Spade is not "another suit" to a
    Club."""

    id: ClassVar[str] = "seeing_double"
    X_MULT: ClassVar[float] = 2  # "X2 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        for i, club in enumerate(scoring_cards):
            if not is_suit(ctx, club, Suit.CLUBS):
                continue
            for j, other in enumerate(scoring_cards):
                if i != j and _is_other_suit(ctx, other):
                    return Effect(x_mult=self.X_MULT)
        return None


def _is_other_suit(ctx: JokerContext, card: Card) -> bool:
    """A card that is not a Club: a Wild card (any suit), or a card whose suit is not Clubs."""
    if card.is_stone():
        return False
    if card.enhancement == "wild":
        return True
    return not is_suit(ctx, card, Suit.CLUBS)
