"""Action codec: a fixed index table for every engine action, and the mask built from legal_actions.

The table is built from the engine's action union (`balatro.actions.Action`). Each action type has
one generator that lists its instances within the bounds below, in a fixed order. Indices never
change for a given version of this file, so a trained policy's output stays meaningful.

Bounds (a hand of at most MAX_HAND cards):
    MAX_HAND = 8           hand positions 0..7. Hand size is 8 in the base game. A larger hand
                           (a Juggle Tag adds 3) has positions the table does not cover; those
                           plays and discards are left out of the mask (`unmappable`).
    MAX_SELECTION = 5      a play or discard is 1 to 5 cards (engine.MAX_SELECTION).
    SHOP_SLOTS = 8         shop offers: 2 random + 2 packs + 1 voucher, plus up to 2 Overstock.
    PACK_CHOICES = 5       a mega pack shows 5 cards.
    CONSUMABLE_SLOTS = 4   base 2, plus vouchers that add slots.
    JOKER_SLOTS = 10       base 5, plus vouchers and editions that add slots.

A selection is a canonical sorted tuple of distinct hand positions. Targets of PickPackItem and
UseConsumable are selections of 0 to MAX_SELECTION cards (0 is the empty tuple).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from itertools import combinations
from typing import Any, get_args

from balatro.actions import (
    Action,
    BuyOffer,
    Discard,
    LeaveShop,
    MoveConsumable,
    MoveJoker,
    OpenPack,
    PickPackItem,
    PlayCards,
    Reroll,
    RerollBoss,
    SelectBlind,
    SellConsumable,
    SellJoker,
    SkipPack,
    UseConsumable,
)

MAX_HAND = 8
MAX_SELECTION = 5
SHOP_SLOTS = 8
PACK_CHOICES = 5
CONSUMABLE_SLOTS = 4
JOKER_SLOTS = 10


def _selections(size_low: int, size_high: int) -> list[tuple[int, ...]]:
    """Canonical selections of hand positions with sizes from size_low to size_high."""
    return [
        sel
        for size in range(size_low, size_high + 1)
        for sel in combinations(range(MAX_HAND), size)
    ]


def _play_selections() -> list[tuple[int, ...]]:
    return _selections(1, MAX_SELECTION)


def _target_selections() -> list[tuple[int, ...]]:
    return _selections(0, MAX_SELECTION)


def _gen_play() -> Iterator[Action]:
    return (PlayCards(sel) for sel in _play_selections())


def _gen_discard() -> Iterator[Action]:
    return (Discard(sel) for sel in _play_selections())


def _gen_select_blind() -> Iterator[Action]:
    return (SelectBlind(skip=skip) for skip in (False, True))


def _gen_reroll_boss() -> Iterator[Action]:
    return iter((RerollBoss(),))


def _gen_buy() -> Iterator[Action]:
    return (BuyOffer(slot) for slot in range(SHOP_SLOTS))


def _gen_open_pack() -> Iterator[Action]:
    return (OpenPack(slot) for slot in range(SHOP_SLOTS))


def _gen_pick_pack() -> Iterator[Action]:
    return (
        PickPackItem(choice, targets)
        for choice in range(PACK_CHOICES)
        for targets in _target_selections()
    )


def _gen_skip_pack() -> Iterator[Action]:
    return iter((SkipPack(),))


def _gen_reroll() -> Iterator[Action]:
    return iter((Reroll(),))


def _gen_leave_shop() -> Iterator[Action]:
    return iter((LeaveShop(),))


def _gen_sell_joker() -> Iterator[Action]:
    return (SellJoker(slot) for slot in range(JOKER_SLOTS))


def _gen_sell_consumable() -> Iterator[Action]:
    return (SellConsumable(slot) for slot in range(CONSUMABLE_SLOTS))


def _gen_use_consumable() -> Iterator[Action]:
    return (
        UseConsumable(slot, targets)
        for slot in range(CONSUMABLE_SLOTS)
        for targets in _target_selections()
    )


def _gen_move_joker() -> Iterator[Action]:
    return (
        MoveJoker(src, dst)
        for src in range(JOKER_SLOTS)
        for dst in range(JOKER_SLOTS)
        if src != dst
    )


def _gen_move_consumable() -> Iterator[Action]:
    return (
        MoveConsumable(src, dst)
        for src in range(CONSUMABLE_SLOTS)
        for dst in range(CONSUMABLE_SLOTS)
        if src != dst
    )


# One generator per action type. _build_table checks that every type in the engine's union has one.
_GENERATORS: dict[type, Callable[[], Iterable[Action]]] = {
    PlayCards: _gen_play,
    Discard: _gen_discard,
    SelectBlind: _gen_select_blind,
    RerollBoss: _gen_reroll_boss,
    BuyOffer: _gen_buy,
    OpenPack: _gen_open_pack,
    PickPackItem: _gen_pick_pack,
    SkipPack: _gen_skip_pack,
    Reroll: _gen_reroll,
    LeaveShop: _gen_leave_shop,
    SellJoker: _gen_sell_joker,
    SellConsumable: _gen_sell_consumable,
    UseConsumable: _gen_use_consumable,
    MoveJoker: _gen_move_joker,
    MoveConsumable: _gen_move_consumable,
}


def _build_table() -> tuple[Action, ...]:
    table: list[Action] = []
    for action_type in get_args(Action):
        generator = _GENERATORS.get(action_type)
        if generator is None:
            raise AssertionError(f"no codec generator for {action_type.__name__}")
        table.extend(generator())
    return tuple(table)


ACTIONS: tuple[Action, ...] = _build_table()
ACTION_COUNT: int = len(ACTIONS)
_INDEX: dict[Any, int] = {action: i for i, action in enumerate(ACTIONS)}
if len(_INDEX) != ACTION_COUNT:
    raise RuntimeError("the action table has duplicate entries")


def encode_action(action: Action) -> int:
    """The index of an action. Raises ValueError if it is outside the table's bounds."""
    try:
        return _INDEX[action]
    except KeyError:
        raise ValueError(f"{action!r} is outside the codec bounds (see rl/codec.py)") from None


def has_index(action: Action) -> bool:
    """True if the action is inside the table's bounds (so it can be encoded)."""
    return action in _INDEX


def decode_action(index: int) -> Action:
    """The action at an index."""
    if not 0 <= index < ACTION_COUNT:
        raise ValueError(f"action index {index} out of range 0..{ACTION_COUNT - 1}")
    return ACTIONS[index]


def mask_from_actions(actions: Iterable[Action]) -> tuple[list[bool], int]:
    """The action mask for a set of legal actions, and how many of them have no index."""
    mask = [False] * ACTION_COUNT
    unmappable = 0
    for action in actions:
        index = _INDEX.get(action)
        if index is None:
            unmappable += 1
        else:
            mask[index] = True
    return mask, unmappable
