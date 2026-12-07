"""Joker classes for M4 family 3 (bonus per scoring card: suits, ranks, face cards) and family 4
(held in hand). Registered with @register_joker. Suit checks go through `is_suit`, so Wild cards
count as every suit and Smeared Joker merges the red and black suits.
"""
from __future__ import annotations

from typing import ClassVar

from balatro.cards import Card
from balatro.enums import Suit
from balatro.joker_classes.common import is_suit, rank
from balatro.jokers import Effect, JokerBase, JokerContext, register_joker

# --- family 3: per-card bonuses (on each scoring card) --------------------------------------


class _SuitBonus(JokerBase):
    """Played cards of one suit give EFFECT when scored."""

    suit: ClassVar[Suit]
    EFFECT: ClassVar[Effect]

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if is_suit(ctx, card, self.suit):
            return self.EFFECT
        return None


@register_joker
class GreedyJoker(_SuitBonus):
    """Greedy Joker: Played cards with Diamond suit give +3 Mult when scored."""

    id: ClassVar[str] = "greedy_joker"
    suit = Suit.DIAMONDS
    EFFECT = Effect(mult=3)


@register_joker
class LustyJoker(_SuitBonus):
    """Lusty Joker: Played cards with Heart suit give +3 Mult when scored."""

    id: ClassVar[str] = "lusty_joker"
    suit = Suit.HEARTS
    EFFECT = Effect(mult=3)


@register_joker
class WrathfulJoker(_SuitBonus):
    """Wrathful Joker: Played cards with Spade suit give +3 Mult when scored."""

    id: ClassVar[str] = "wrathful_joker"
    suit = Suit.SPADES
    EFFECT = Effect(mult=3)


@register_joker
class GluttonousJoker(_SuitBonus):
    """Gluttonous Joker: Played cards with Club suit give +3 Mult when scored."""

    id: ClassVar[str] = "gluttonous_joker"
    suit = Suit.CLUBS
    EFFECT = Effect(mult=3)


@register_joker
class Arrowhead(_SuitBonus):
    """Arrowhead: Played cards with Spade suit give +50 Chips when scored."""

    id: ClassVar[str] = "arrowhead"
    suit = Suit.SPADES
    EFFECT = Effect(chips=50)


@register_joker
class OnyxAgate(_SuitBonus):
    """Onyx Agate: Played cards with Club suit give +7 Mult when scored."""

    id: ClassVar[str] = "onyx_agate"
    suit = Suit.CLUBS
    EFFECT = Effect(mult=7)


class _RankBonus(JokerBase):
    """Played cards of these ranks (Ace 14, face cards by value) give EFFECT when scored. A Stone
    card has no rank and never matches."""

    ranks: ClassVar[frozenset[int]]
    EFFECT: ClassVar[Effect]

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        value = rank(card)
        if value is not None and value in self.ranks:
            return self.EFFECT
        return None


@register_joker
class Fibonacci(_RankBonus):
    """Fibonacci: Each played Ace, 2, 3, 5, or 8 gives +8 Mult when scored."""

    id: ClassVar[str] = "fibonacci"
    ranks = frozenset({14, 2, 3, 5, 8})
    EFFECT = Effect(mult=8)


@register_joker
class EvenSteven(_RankBonus):
    """Even Steven: Played cards with even rank give +4 Mult when scored (10, 8, 6, 4, 2)."""

    id: ClassVar[str] = "even_steven"
    ranks = frozenset({10, 8, 6, 4, 2})
    EFFECT = Effect(mult=4)


@register_joker
class OddTodd(_RankBonus):
    """Odd Todd: Played cards with odd rank give +31 Chips when scored (A, 9, 7, 5, 3)."""

    id: ClassVar[str] = "odd_todd"
    ranks = frozenset({14, 9, 7, 5, 3})
    EFFECT = Effect(chips=31)


@register_joker
class Scholar(_RankBonus):
    """Scholar: Played Aces give +20 Chips and +4 Mult when scored."""

    id: ClassVar[str] = "scholar"
    ranks = frozenset({14})
    EFFECT = Effect(chips=20, mult=4)


@register_joker
class WalkieTalkie(_RankBonus):
    """Walkie Talkie: Each played 10 or 4 gives +10 Chips and +4 Mult when scored."""

    id: ClassVar[str] = "walkie_talkie"
    ranks = frozenset({10, 4})
    EFFECT = Effect(chips=10, mult=4)


@register_joker
class Triboulet(_RankBonus):
    """Triboulet: Played Kings and Queens each give X2 Mult when scored."""

    id: ClassVar[str] = "triboulet"
    ranks = frozenset({13, 12})
    EFFECT = Effect(x_mult=2)


class _FaceBonus(JokerBase):
    """Played face cards (J, Q, K; every card under Pareidolia) give EFFECT when scored."""

    EFFECT: ClassVar[Effect]

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if ctx.is_face(card):
            return self.EFFECT
        return None


@register_joker
class ScaryFace(_FaceBonus):
    """Scary Face: Played face cards give +30 Chips when scored."""

    id: ClassVar[str] = "scary_face"
    EFFECT = Effect(chips=30)


@register_joker
class SmileyFace(_FaceBonus):
    """Smiley Face: Played face cards give +5 Mult when scored."""

    id: ClassVar[str] = "smiley_face"
    EFFECT = Effect(mult=5)


@register_joker
class Photograph(JokerBase):
    """Photograph: First played face card gives X2 Mult when scored. "First" is the first scoring
    face card (scoring cards are in played order); when the engine does not pass the scoring
    cards, the played cards are used."""

    id: ClassVar[str] = "photograph"
    X_MULT: ClassVar[float] = 2  # "X2 Mult"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        pool = ctx.scoring or tuple(played)
        first = next((c for c in pool if ctx.is_face(c)), None)
        if first is card:
            return Effect(x_mult=self.X_MULT)
        return None


# --- family 4: held-in-hand bonuses ---------------------------------------------------------


@register_joker
class RaisedFist(JokerBase):
    """Raised Fist: Adds double the rank of lowest ranked card held in hand to Mult. The lowest
    card is the first one of that rank in hand order; Stone cards are left out."""

    id: ClassVar[str] = "raised_fist"
    MULT_PER_RANK: ClassVar[int] = 2  # "double the rank"

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        if card.is_stone():
            return None
        held = [c for c in (ctx.held or (card,)) if not c.is_stone()]
        if not held:
            return None
        lowest = min(c.rank.value for c in held)
        first = next(c for c in held if c.rank.value == lowest)
        if first is card:
            return Effect(mult=self.MULT_PER_RANK * lowest)
        return None


@register_joker
class Baron(JokerBase):
    """Baron: Each King held in hand gives X1.5 Mult."""

    id: ClassVar[str] = "baron"
    X_MULT: ClassVar[float] = 1.5  # "X1.5 Mult"

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        if rank(card) == 13:
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class ShootTheMoon(JokerBase):
    """Shoot the Moon: Each Queen held in hand gives +13 Mult."""

    id: ClassVar[str] = "shoot_the_moon"
    MULT: ClassVar[int] = 13  # "+13 Mult"

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        if rank(card) == 12:
            return Effect(mult=self.MULT)
        return None


@register_joker
class Blackboard(JokerBase):
    """Blackboard: X3 Mult if all cards held in hand are Spades or Clubs. An empty hand counts
    (every card in it is black), and Wild cards are red or black as the suit check allows, so a
    Wild card in hand breaks it."""

    id: ClassVar[str] = "blackboard"
    X_MULT: ClassVar[float] = 3  # "X3 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if all(
            not (is_suit(ctx, c, Suit.HEARTS) or is_suit(ctx, c, Suit.DIAMONDS)) for c in ctx.held
        ):
            return Effect(x_mult=self.X_MULT)
        return None
