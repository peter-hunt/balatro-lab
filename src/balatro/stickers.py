"""Sticker effects that happen at round end. Data in data/stickers.yaml.

Rental      lose money_per_round dollars each round, charged before round payouts.
Perishable  count one more round. Debuffing happens in jokers.is_debuffed.
Eternal     has no round-end effect. shop.sell_joker and the legal sell list refuse it.
"""
from __future__ import annotations

from dataclasses import replace

from balatro import screens
from balatro.content.registry import ContentStore
from balatro.jokers import PERISHABLE, JokerInstance
from balatro.state import RunState

RENTAL = "rental"


def round_end(state: RunState, store: ContentStore) -> tuple[RunState, list[tuple[str, int]]]:
    """Charge Rental and count Perishable rounds. Jokers are copied, never changed in place.
    Returns the state and the cash-out entries for the Rental charges."""
    money = state.money
    entries: list[tuple[str, int]] = []
    jokers: list[JokerInstance] = []
    for joker in state.jokers:
        if RENTAL in joker.stickers:
            charge = store.stickers[RENTAL].money_per_round
            money -= charge
            label = screens.cash_out_text("rental", {"name": store.jokers[joker.id].name})
            entries.append((label, -charge))
        if PERISHABLE in joker.stickers:
            joker = replace(joker, perish_rounds=joker.perish_rounds + 1)
        jokers.append(joker)
    return replace(state, money=money, jokers=tuple(jokers)), entries
