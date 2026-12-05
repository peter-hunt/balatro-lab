"""Test helpers: build cards from short strings like "10H", "AS", "2C"."""
from __future__ import annotations

from balatro.cards import Card
from balatro.enums import Rank, Suit

_RANKS = {
    "2": Rank.TWO,
    "3": Rank.THREE,
    "4": Rank.FOUR,
    "5": Rank.FIVE,
    "6": Rank.SIX,
    "7": Rank.SEVEN,
    "8": Rank.EIGHT,
    "9": Rank.NINE,
    "10": Rank.TEN,
    "J": Rank.JACK,
    "Q": Rank.QUEEN,
    "K": Rank.KING,
    "A": Rank.ACE,
}
_SUITS = {"S": Suit.SPADES, "H": Suit.HEARTS, "C": Suit.CLUBS, "D": Suit.DIAMONDS}


def card(text: str, **kwargs: object) -> Card:
    rank, suit = text[:-1], text[-1]
    return Card(_RANKS[rank], _SUITS[suit], **kwargs)  # type: ignore[arg-type]


def cards(*texts: str) -> list[Card]:
    return [card(t) for t in texts]


def started_run(seed: int, store, **kwargs):
    """A run with its first small blind already dealt (new_run, then SelectBlind)."""
    from balatro.actions import SelectBlind
    from balatro.engine import new_run, step

    return step(new_run(seed, store, **kwargs), store, SelectBlind()).state
