"""Closed sets fixed by the game rules. Open, content-driven sets use string ids instead."""
from __future__ import annotations

from enum import Enum


class Suit(Enum):
    SPADES = "spades"
    HEARTS = "hearts"
    CLUBS = "clubs"
    DIAMONDS = "diamonds"


class Rank(Enum):
    """Card ranks with their numeric value for ordering and straights (Ace is high or low)."""

    TWO = 2
    THREE = 3
    FOUR = 4
    FIVE = 5
    SIX = 6
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13
    ACE = 14


class HandType(Enum):
    """Poker hand categories. Values match ids in data/hands.toml."""

    HIGH_CARD = "high_card"
    PAIR = "pair"
    TWO_PAIR = "two_pair"
    THREE_OF_A_KIND = "three_of_a_kind"
    STRAIGHT = "straight"
    FLUSH = "flush"
    FULL_HOUSE = "full_house"
    FOUR_OF_A_KIND = "four_of_a_kind"
    STRAIGHT_FLUSH = "straight_flush"
    FIVE_OF_A_KIND = "five_of_a_kind"
    FLUSH_HOUSE = "flush_house"
    FLUSH_FIVE = "flush_five"


class ConsumableKind(Enum):
    PLANET = "planet"
    TAROT = "tarot"
    SPECTRAL = "spectral"


class Phase(Enum):
    BLIND_SELECT = "blind_select"
    PLAYING = "playing"
    SHOP = "shop"
    WON = "won"
    LOST = "lost"


class BlindKind(Enum):
    SMALL = "small"
    BIG = "big"
    BOSS = "boss"
