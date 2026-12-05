"""Actions a player (or agent) can take.

Conventions:
- Positions, not ids. Hand, jokers and consumables are referenced by index at the moment the
  action is generated. Every step returns a new state, so positions are re-derived each decision.
  An action that no longer matches the state is rejected by step() with ValueError.
- Selections are atomic. An action carries its whole selection (play 3 cards, use a tarot on
  2 cards, pick a pack item with its targets). The engine never holds a half-made choice, so
  legal_actions() is exactly the set of complete decisions.
- Selections are canonical: sorted, unique, length within the rule's bounds.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PlayCards:
    """Play 1-5 cards from the hand. Indices into RoundState.hand."""

    indices: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Discard:
    """Discard 1-5 cards from the hand. Costs a discard, not a hand."""

    indices: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class SelectBlind:
    """Play the upcoming blind, or skip it for its tag (small and big blinds only).

    skip=True is never offered for the boss, and gives the tag from tags.draw_tag."""

    skip: bool = False


@dataclass(frozen=True, slots=True)
class RerollBoss:
    """Replace the upcoming boss with a new draw, for $10. Needs Director's Cut or Retcon.

    Offered in BLIND_SELECT only, while the next blind is the boss."""


@dataclass(frozen=True, slots=True)
class BuyOffer:
    slot: int


@dataclass(frozen=True, slots=True)
class OpenPack:
    """Open a booster pack offered in the shop. Enters PackState."""

    slot: int


@dataclass(frozen=True, slots=True)
class PickPackItem:
    """Take one item from an open pack, with its targets if the item needs them.

    `choice` indexes PackState.choices. `targets` is a canonical selection drawn from the
    target pool declared by the item (hand, jokers or consumables). Empty if none is needed.
    """

    choice: int
    targets: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class SkipPack:
    """Leave the pack without taking anything. Always legal while a pack is open."""


@dataclass(frozen=True, slots=True)
class Reroll:
    pass


@dataclass(frozen=True, slots=True)
class LeaveShop:
    pass


@dataclass(frozen=True, slots=True)
class SellJoker:
    slot: int


@dataclass(frozen=True, slots=True)
class SellConsumable:
    slot: int


@dataclass(frozen=True, slots=True)
class UseConsumable:
    """Use a consumable. `targets` is drawn from the item's target pool (see PickPackItem)."""

    slot: int
    targets: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class MoveJoker:
    """Move the joker at `src` to position `dst` (remove then insert, not a swap).

    Order matters: scoring applies joker effects in slot order, and copy effects
    (for example Blueprint, which copies the joker to its right) depend on position.
    """

    src: int
    dst: int


@dataclass(frozen=True, slots=True)
class MoveConsumable:
    """Reorder consumables. Cosmetic unless a content effect depends on slot order."""

    src: int
    dst: int


Action = (
    PlayCards
    | Discard
    | SelectBlind
    | RerollBoss
    | BuyOffer
    | OpenPack
    | PickPackItem
    | SkipPack
    | Reroll
    | LeaveShop
    | SellJoker
    | SellConsumable
    | UseConsumable
    | MoveJoker
    | MoveConsumable
)
