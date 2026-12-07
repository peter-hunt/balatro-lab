"""Voucher unlocks: run counters, lifetime totals from a profile, and the unlock conditions.

The engine stays pure. A run starts with the profile's lifetime `profile_totals` and
`profile_unlocked` (empty in tests and replays, so a fresh profile). The run adds its own
`stats` as it goes (`track`, called by engine.step). An upgraded voucher is unlocked when it is in
`profile_unlocked` or its condition holds for totals + this run. The CLI saves the profile
(cli/profile_store.py) after every action, so an unlock earned once stays.

Stat keys: plain keys are summed over runs; MAX_KEYS take the largest value; keys starting with
`run_` live only in the current run and are never saved; `blind:<id>` marks a discovered blind.
Rulings (the wiki gives only the condition text): shop spending counts purchases, packs and
rerolls; tarots and planets "from packs" count each pick from an Arcana or Celestial pack (the
engine uses them at once); a Max-interest round is one where the interest paid hit the cap.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

from balatro.actions import (
    Action,
    BuyOffer,
    Discard,
    OpenPack,
    PickPackItem,
    PlayCards,
    Reroll,
)
from balatro.content.registry import ContentStore
from balatro.state import RunState

MAX_KEYS = frozenset({"max_ante", "interest_best"})
RUN_PREFIX = "run_"
BLIND_PREFIX = "blind:"


def bump(state: RunState, key: str, amount: int = 1) -> RunState:
    return replace(state, stats={**state.stats, key: state.stats.get(key, 0) + amount})


def set_max(state: RunState, key: str, value: int) -> RunState:
    if value <= state.stats.get(key, 0):
        return state
    return replace(state, stats={**state.stats, key: value})


def note_blinds(state: RunState) -> RunState:
    """Mark the blinds shown so far as discovered: small, big, and this ante's boss."""
    keys = ["small", "big"]
    if state.ante_boss:
        keys.append(state.ante_boss)
    new = {BLIND_PREFIX + k: 1 for k in keys if BLIND_PREFIX + k not in state.stats}
    return replace(state, stats={**state.stats, **new}) if new else state


def interest_round(state: RunState, maxed: bool) -> RunState:
    """Called when a round's interest is paid. Tracks the run of consecutive maxed rounds."""
    streak = state.stats.get("run_interest_streak", 0) + 1 if maxed else 0
    state = replace(state, stats={**state.stats, "run_interest_streak": streak})
    return set_max(state, "interest_best", streak)


def track(before: RunState, action: Action, after: RunState) -> RunState:
    """Count what `action` did, from the states around it. Returns `after` with updated stats."""
    state = after
    spent = max(0, before.money - after.money)
    if isinstance(action, PlayCards):
        state = bump(state, "cards_played", len(action.indices))
    elif isinstance(action, Discard):
        state = bump(state, "cards_discarded", len(action.indices))
    elif isinstance(action, Reroll):
        state = bump(bump(state, "rerolls"), "shop_spent", spent)
    elif isinstance(action, OpenPack):
        state = bump(state, "shop_spent", spent)
    elif isinstance(action, BuyOffer) and before.shop is not None:
        offer = before.shop.offers[action.slot]
        state = bump(state, "shop_spent", spent)
        if offer is not None:
            if offer.kind in ("tarot", "planet"):
                state = bump(state, f"{offer.kind}_bought")
            elif offer.kind == "playing_card":
                state = bump(state, "playing_cards_bought")
            elif offer.kind == "voucher":
                state = bump(state, "run_vouchers")
                if offer.item_id == "blank":
                    state = bump(state, "blank_redeemed")
    elif isinstance(action, PickPackItem) and before.pack is not None:
        kind = before.pack.choices[action.choice].kind
        if kind in ("tarot", "planet"):
            state = bump(state, f"{kind}_pack_used")
    state = set_max(state, "max_ante", after.ante)
    return note_blinds(state)


def totals(state: RunState) -> dict[str, int]:
    """Lifetime totals plus this run's stats (max keys take the larger, run_ keys count)."""
    out = dict(state.profile_totals)
    for key, value in state.stats.items():
        if key in MAX_KEYS:
            out[key] = max(out.get(key, 0), value)
        elif key.startswith(BLIND_PREFIX):
            out[key] = 1
        else:
            out[key] = out.get(key, 0) + value
    return out


def persistent_totals(state: RunState) -> dict[str, int]:
    """The totals to save in the profile: everything except this run's `run_` counters."""
    return {k: v for k, v in totals(state).items() if not k.startswith(RUN_PREFIX)}


def _edition_jokers(state: RunState) -> int:
    return sum(1 for j in state.jokers if j.edition != "base")


Condition = Callable[[RunState, Mapping[str, int]], bool]

CONDITIONS: dict[str, Condition] = {
    "overstock_plus": lambda s, t: t.get("shop_spent", 0) >= 2500,
    "liquidation": lambda s, t: s.stats.get("run_vouchers", 0) >= 10,
    "glow_up": lambda s, t: _edition_jokers(s) >= 5,
    "reroll_glut": lambda s, t: t.get("rerolls", 0) >= 100,
    "omen_globe": lambda s, t: t.get("tarot_pack_used", 0) >= 25,
    "observatory": lambda s, t: t.get("planet_pack_used", 0) >= 25,
    "nacho_tong": lambda s, t: t.get("cards_played", 0) >= 2500,
    "recyclomancy": lambda s, t: t.get("cards_discarded", 0) >= 2500,
    "tarot_tycoon": lambda s, t: t.get("tarot_bought", 0) >= 50,
    "planet_tycoon": lambda s, t: t.get("planet_bought", 0) >= 50,
    "money_tree": lambda s, t: t.get("interest_best", 0) >= 10,
    "antimatter": lambda s, t: t.get("blank_redeemed", 0) >= 10,
    "illusion": lambda s, t: t.get("playing_cards_bought", 0) >= 20,
    "petroglyph": lambda s, t: t.get("max_ante", 0) >= 12,
    "retcon": lambda s, t: sum(1 for k in t if k.startswith(BLIND_PREFIX)) >= 25,
    "palette": lambda s, t: s.rules.hand_size <= 5,
}


def progress(state: RunState, voucher_id: str) -> str:
    """Human text for how far an unlock is: 'unlocked', or a current/target figure."""
    if voucher_unlocked(state, voucher_id):
        return "unlocked"
    t = totals(state)
    keys = {
        "overstock_plus": ("shop_spent", 2500), "reroll_glut": ("rerolls", 100),
        "omen_globe": ("tarot_pack_used", 25), "observatory": ("planet_pack_used", 25),
        "nacho_tong": ("cards_played", 2500), "recyclomancy": ("cards_discarded", 2500),
        "tarot_tycoon": ("tarot_bought", 50), "planet_tycoon": ("planet_bought", 50),
        "money_tree": ("interest_best", 10), "antimatter": ("blank_redeemed", 10),
        "illusion": ("playing_cards_bought", 20), "petroglyph": ("max_ante", 12),
        "liquidation": ("run_vouchers", 10), "glow_up": ("run_edition_jokers", 5),
    }
    if voucher_id == "retcon":
        return f"{sum(1 for k in t if k.startswith(BLIND_PREFIX))}/25"
    if voucher_id == "glow_up":
        return f"{_edition_jokers(state)}/5"
    if voucher_id == "liquidation":
        return f"{state.stats.get('run_vouchers', 0)}/10 this run"
    if voucher_id == "palette":
        return f"hand size {state.rules.hand_size}/5"
    key, goal = keys[voucher_id]
    return f"{t.get(key, 0)}/{goal}"


def voucher_unlocked(state: RunState, voucher_id: str, store: ContentStore | None = None) -> bool:
    """Base vouchers are always unlocked. An upgraded one is when saved in the profile or when its
    condition holds now."""
    if voucher_id in state.profile_unlocked:
        return True
    condition = CONDITIONS.get(voucher_id)
    return condition is not None and condition(state, totals(state))


def unlocked_set(state: RunState) -> frozenset[str]:
    """Every upgraded voucher unlocked right now (for the profile to keep)."""
    return frozenset(v for v in CONDITIONS if voucher_unlocked(state, v))
