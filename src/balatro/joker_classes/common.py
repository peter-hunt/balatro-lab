"""Helpers shared by the joker class modules: suit and rank tests that respect Wild and Stone
cards and Smeared Joker."""
from __future__ import annotations

from balatro.cards import Card
from balatro.enums import Suit
from balatro.jokers import JokerContext

RED = frozenset({Suit.HEARTS, Suit.DIAMONDS})
SMEARED_GROUPS = (RED, frozenset({Suit.SPADES, Suit.CLUBS}))


def is_suit(ctx: JokerContext, card: Card, suit: Suit) -> bool:
    """Does this card count as `suit` for a suit-based joker? Stone cards count as no suit,
    Wild cards count as every suit, and under Smeared Joker a suit counts as its colour."""
    if card.is_stone():
        return False
    if card.enhancement == "wild" or card.suit is suit:
        return True
    return ctx.smeared and (card.suit in RED) == (suit in RED)


def rank(card: Card) -> int | None:
    """Rank value (Ace 14), or None for a Stone card, which has no rank for these jokers."""
    return None if card.is_stone() else card.rank.value
