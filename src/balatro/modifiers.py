"""Editions and stickers on jokers that are offered: shop jokers and Buffoon pack jokers.

Odds are from balatrowiki.org, Card modifiers, "Appearance rates > Jokers" (page revision of
9 October 2026), per joker item:
  Edition   Negative 0.3% always. Poly / Holo / Foil depend on the voucher the run owns:
            None 0.3 / 1.4 / 2, Hone 0.9 / 2.8 / 4, Glow Up 2.1 / 5.6 / 8 (percent).
            Base is the rest.
  Sticker   Eternal, Perishable and Rental are 30% each, on a stake that unlocks them.
            Eternal and Perishable cannot both be on a joker, so they come from one draw
            (30 / 30 / 40 for neither). Rental is its own draw.
Stake gates (min_stake) and sticker effects are in data/stickers.yaml; prices in editions.yaml.
Each roll is one draw on the caller's random stream.
"""
from __future__ import annotations

from dataclasses import replace

from balatro import vouchers
from balatro.content.registry import ContentStore
from balatro.state import RunState

NEGATIVE_PCT = 0.3
STICKER_PCT = 30.0
RENTAL = "rental"
LEGENDARY_COST = 20  # docs/shop.md: a Legendary joker has a $20 base cost
_EXCLUSIVE_STICKERS = ("eternal", "perishable")  # conflicts: they cannot share a joker

# (poly, holo, foil) percent, by the voucher the run owns. Glow Up supersedes Hone.
_RATES_GLOW_UP = (2.1, 5.6, 8.0)
_RATES_HONE = (0.9, 2.8, 4.0)
_RATES_NONE = (0.3, 1.4, 2.0)


def _edition_rates(state: RunState) -> tuple[float, float, float]:
    if vouchers.voucher_active(state, "glow_up"):
        return _RATES_GLOW_UP
    if vouchers.voucher_active(state, "hone"):
        return _RATES_HONE
    return _RATES_NONE


def roll_edition(state: RunState, key: str) -> tuple[str, RunState]:
    """One draw: base, foil, holographic, polychrome or negative, with the wiki's odds."""
    poly, holo, foil = _edition_rates(state)
    ids = ("base", "foil", "holographic", "polychrome", "negative")
    weights = (
        100.0 - (NEGATIVE_PCT + poly + holo + foil),
        foil,
        holo,
        poly,
        NEGATIVE_PCT,
    )
    index, rng = state.rng.draw_weighted(key, weights)
    return ids[index], replace(state, rng=rng)


def roll_stickers(
    state: RunState, store: ContentStore, key: str, joker_id: str
) -> tuple[tuple[str, ...], RunState]:
    """Stickers for a new joker, gated by the run's stake and each sticker's excluded list."""
    level = store.stakes[state.stake].level

    def allowed(sticker_id: str) -> bool:
        sticker = store.stickers[sticker_id]
        return level >= store.stakes[sticker.min_stake].level and joker_id not in sticker.excluded

    stickers: list[str] = []
    exclusive = [sid for sid in _EXCLUSIVE_STICKERS if allowed(sid)]
    if exclusive:
        weights = [STICKER_PCT] * len(exclusive) + [100.0 - STICKER_PCT * len(exclusive)]
        index, rng = state.rng.draw_weighted(key, weights)
        state = replace(state, rng=rng)
        if index < len(exclusive):
            stickers.append(exclusive[index])
    if allowed(RENTAL):
        index, rng = state.rng.draw_weighted(key, [STICKER_PCT, 100.0 - STICKER_PCT])
        state = replace(state, rng=rng)
        if index == 0:
            stickers.append(RENTAL)
    return tuple(stickers), state


def roll_joker(
    state: RunState, store: ContentStore, key: str, joker_id: str
) -> tuple[str, tuple[str, ...], RunState]:
    """Edition and stickers for a newly offered joker."""
    edition, state = roll_edition(state, key)
    stickers, state = roll_stickers(state, store, key, joker_id)
    return edition, stickers, state


def list_price(store: ContentStore, joker_id: str, edition: str, stickers: tuple[str, ...]) -> int:
    """The shop price of a joker with this edition and these stickers, before discounts.
    Rental sets the price to its sticker price; otherwise the joker's cost plus its edition's.
    A legendary joker has no cost in the data (it is never a shop item, only a Soul's gift); it
    is priced at LEGENDARY_COST, the base cost docs/shop.md gives for it."""
    rental_price = store.stickers[RENTAL].price
    if RENTAL in stickers and rental_price is not None:
        return rental_price
    cost = store.jokers[joker_id].cost
    if cost is None:
        cost = LEGENDARY_COST
    return cost + (store.editions[edition].cost_joker or 0)
