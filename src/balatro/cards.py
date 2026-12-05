"""Playing cards and decks. Enhancements, editions and seals are content ids, not enums."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from balatro.enums import Rank, Suit
from balatro.rng import RngState


@dataclass(frozen=True, slots=True)
class Card:
    """A playing card. A Stone card keeps its hidden rank and suit, which it shows again if its
    enhancement is changed (The Devil, and so on). Stone cards ignore them for hands and chips."""

    rank: Rank
    suit: Suit
    enhancement: str | None = None  # id in content: enhancements.yaml
    # id in content: editions.yaml. Base (None) by default; never Negative.
    edition: str | None = None
    seal: str | None = None  # id in content: seals.yaml
    debuffed: bool = False  # set by boss blinds (round only; never kept in the run's deck)
    face_down: bool = False  # set by boss blinds on draw (hidden; no effect on scoring)
    # Permanent chips added to the card's base chips (Hiker: +5 each time it is scored).
    bonus_chips: int = 0

    def is_stone(self) -> bool:
        return self.enhancement == "stone"

    def counts_as_suit(self, suit: Suit) -> bool:
        """Wild counts as every suit. Stone cards count as no suit. Used by suit-based jokers."""
        if self.is_stone():
            return False
        return self.enhancement == "wild" or self.suit is suit

    def chips(self) -> int:
        """Base chip value. Stone cards have none (their +50 is the enhancement).

        Otherwise: Ace 11, face cards 10, others their rank value.
        """
        return self.rank_chips() + self.bonus_chips

    def rank_chips(self) -> int:
        """Chips from the rank alone, without any permanent bonus."""
        if self.is_stone():
            return 0
        elif self.rank is Rank.ACE:
            return 11
        elif self.rank.value >= 11:
            return 10
        else:
            return int(self.rank.value)


def replace_first(cards: tuple[Card, ...], old: Card, new: Card) -> tuple[Card, ...]:
    """Replace one copy of `old` (compared without round-only flags) by `new` in a run's deck.
    Cards are values, so this changes the first matching copy. Returns `cards` if none matches."""
    target = replace(old, debuffed=False, face_down=False)
    for index, card in enumerate(cards):
        if card == target:
            plain_new = replace(new, debuffed=False, face_down=False)
            return cards[:index] + (plain_new,) + cards[index + 1 :]
    return cards


@dataclass(frozen=True, slots=True)
class Deck:
    cards: tuple[Card, ...]

    @staticmethod
    def standard() -> Deck:
        """The 52-card deck in a fixed order: suits in enum order, ranks ascending."""
        return Deck(tuple(Card(rank, suit) for suit in Suit for rank in Rank))

    def __len__(self) -> int:
        return len(self.cards)

    def draw(self, n: int) -> tuple[tuple[Card, ...], Deck]:
        """Take up to n cards from the top (index 0). Returns (drawn, remaining)."""
        n = max(0, min(n, len(self.cards)))
        return self.cards[:n], Deck(self.cards[n:])

    def shuffled(self, rng: RngState, key: str) -> tuple[Deck, RngState]:
        """Shuffle with the named stream. The caller builds the key (e.g. stream_key("shuffle"))."""
        cards, rng = rng.shuffle(key, self.cards)
        return Deck(tuple(cards)), rng

    def add(self, cards: Sequence[Card]) -> Deck:
        return Deck(self.cards + tuple(cards))
