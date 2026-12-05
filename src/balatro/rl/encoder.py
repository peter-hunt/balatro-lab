"""Observation encoder: a RunState as a fixed-length list of floats. Separate from the engine.

Layout (every value is scaled to about 0..1 by a fixed constant, so the size never changes):
    phase one-hot (BLIND_SELECT, PLAYING, SHOP, WON, LOST)            5
    a pack is open                                                     1
    next blind one-hot (small, big, boss)                              3
    ante / max_ante, money / 100, jokers / 10, consumables / 4         4
    current blind one-hot (small, big, boss), zeros outside a round    3
    hands left / hands per round, discards left / per round            2
    chips scored / target (capped at 1), log10(target) / 8             2
    cards left in the deck / 52                                        1
    hand: MAX_HAND slots of [rank / 14, suit one-hot (4), present]     MAX_HAND * 6
    hand levels: for each hand type, level / 10, chips / 100, mult / 20   12 * 3

The boss is not identified (its id is not in the vector), and jokers and consumables are only
counted, not identified. Both would need their own encoding (a later step). Hand cards beyond
MAX_HAND are not encoded (see rl/codec.py).
"""
from __future__ import annotations

import math

from balatro.cards import Card
from balatro.enums import BlindKind, HandType, Phase, Suit
from balatro.rl.codec import MAX_HAND
from balatro.state import RunState

_PHASES: tuple[Phase, ...] = (Phase.BLIND_SELECT, Phase.PLAYING, Phase.SHOP, Phase.WON, Phase.LOST)
_BLINDS: tuple[BlindKind, ...] = (BlindKind.SMALL, BlindKind.BIG, BlindKind.BOSS)
_SUITS: tuple[Suit, ...] = tuple(Suit)
_HAND_TYPES: tuple[HandType, ...] = tuple(HandType)
_DECK_NORM = 52.0
_CARD_WIDTH = 1 + len(_SUITS) + 1  # rank, suit one-hot, present; see _card_block


def _one_hot(value: object, options: tuple[object, ...]) -> list[float]:
    return [1.0 if value == option else 0.0 for option in options]


def _card_block(card: Card | None) -> list[float]:
    if card is None:
        return [0.0] * _CARD_WIDTH
    return [card.rank.value / 14.0, *_one_hot(card.suit, _SUITS), 1.0]


def encode(state: RunState) -> list[float]:
    """The observation for a state. Its length is OBS_SIZE, whatever the state."""
    out: list[float] = []
    out.extend(_one_hot(state.phase, _PHASES))
    out.append(1.0 if state.pack is not None else 0.0)
    out.extend(_one_hot(state.next_blind, _BLINDS))
    out.append(state.ante / max(1, state.rules.max_ante))
    out.append(min(max(state.money, 0), 100) / 100.0)
    out.append(min(len(state.jokers), 10) / 10.0)
    out.append(min(len(state.consumables), 4) / 4.0)

    r = state.round
    if r is None:
        out.extend([0.0] * 3)  # current blind
        out.extend([0.0] * 2)  # hands and discards
        out.extend([0.0] * 2)  # progress and target
        out.append(0.0)  # deck
        out.extend([0.0] * (MAX_HAND * _CARD_WIDTH))
    else:
        target = max(r.blind.target_chips, 1)
        out.extend(_one_hot(r.blind.kind, _BLINDS))
        out.append(r.hands_left / max(1, state.rules.hands_per_round))
        out.append(r.discards_left / max(1, state.rules.discards_per_round))
        out.append(min(r.chips_scored / target, 1.0))
        out.append(math.log10(target) / 8.0)
        out.append(len(r.deck) / _DECK_NORM)
        for i in range(MAX_HAND):
            out.extend(_card_block(r.hand[i] if i < len(r.hand) else None))

    for hand_type in _HAND_TYPES:
        level = state.hand_levels.get(hand_type)
        if level is None:
            out.extend([0.0, 0.0, 0.0])
        else:
            out.extend([level.level / 10.0, level.chips / 100.0, level.mult / 20.0])
    return out


OBS_SIZE: int = (
    len(_PHASES) + 1 + len(_BLINDS) + 4 + len(_BLINDS) + 2 + 2 + 1
    + MAX_HAND * _CARD_WIDTH + 3 * len(_HAND_TYPES)
)
