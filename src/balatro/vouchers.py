"""Vouchers: bought in the shop, kept for the whole run. Data: data/vouchers.yaml.

Two kinds of effect, matching the two places they are read:
  - Permanent rule changes (Grabber +1 hand, Paint Brush +1 hand size, Antimatter +1 joker
    slot, Crystal Ball +1 consumable slot, Hieroglyph and Petroglyph's hands and discards, and so
    on) are applied to RunState.rules when the voucher is bought. They apply from the next round,
    since a round deals its hand at start.
  - Ongoing effects are read from RunState.vouchers by the code that needs them, via
    voucher_active() or one of the functions below:
      interest_cap           economy.interest (Seed Money, Money Tree)
      telescope_planet       packs.open_pack, Celestial packs (Telescope)
      observatory_mult       engine._play, passed to scoring.score_hand (Observatory)
      spectral_replace_chance packs.py, Arcana packs (Omen Globe)
      Overstock, Clearance Sale, Reroll Surplus, the shop card weights: shop.py
      Hone and Glow Up: modifiers.py (edition odds of jokers offered in the shop and packs)

Director's Cut and Retcon are read by blinds.py (boss rerolls), not here. Hieroglyph and
Petroglyph also lower the current ante when bought (see _lower_ante).

Magic Trick and Illusion: shop.py draws the playing cards (Illusion's enhancements and editions),
and buy() adds the card to the run's deck. Liquidation: shop.discount_percent (50%) also lowers
the sell values of owned jokers and consumables, since they are half the discounted price.
Blank does nothing (it can be bought again and only unlocks Antimatter). Upgraded vouchers
(Illusion, Liquidation, Petroglyph, ...) are refused here: unlock progress is not tracked.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from balatro.content.registry import ContentStore
from balatro.enums import HandType
from balatro.state import RunRules, RunState

RuleChange = Callable[[RunRules], RunRules]

BASE_INTEREST_CAP = 5  # $ per round (economy.py)
SEED_MONEY_CAP = 10  # Seed Money: interest cap per round
MONEY_TREE_CAP = 20  # Money Tree: interest cap per round (supersedes Seed Money)
OBSERVATORY_X = 1.5  # Observatory: X per planet card held for the played hand
OMEN_GLOBE_SPECTRAL_CHANCE = 0.2  # Omen Globe: each card of an Arcana pack, Tarot -> Spectral

# Permanent rule changes, keyed by voucher id. Each is applied once, when bought.
_RULE_CHANGES: dict[str, RuleChange] = {
    "crystal_ball": lambda r: replace(r, consumable_slots=r.consumable_slots + 1),
    "grabber": lambda r: replace(r, hands_per_round=r.hands_per_round + 1),
    "nacho_tong": lambda r: replace(r, hands_per_round=r.hands_per_round + 1),
    "hieroglyph": lambda r: replace(r, hands_per_round=max(1, r.hands_per_round - 1)),
    "wasteful": lambda r: replace(r, discards_per_round=r.discards_per_round + 1),
    "recyclomancy": lambda r: replace(r, discards_per_round=r.discards_per_round + 1),
    "petroglyph": lambda r: replace(r, discards_per_round=max(0, r.discards_per_round - 1)),
    "paint_brush": lambda r: replace(r, hand_size=r.hand_size + 1),
    "palette": lambda r: replace(r, hand_size=r.hand_size + 1),
    "antimatter": lambda r: replace(r, joker_slots=r.joker_slots + 1),
}

# Vouchers that lower the ante when bought (Hieroglyph: -1 Ante, Petroglyph: -1 Ante).
_ANTE_LOWERING = frozenset({"hieroglyph", "petroglyph"})


def voucher_active(state: RunState, voucher_id: str) -> bool:
    return voucher_id in state.vouchers


def interest_cap(state: RunState) -> int:
    """The most interest one round pays. Money Tree supersedes Seed Money. Green Deck earns no
    interest at all (rules.earns_interest), so its cap does not matter."""
    if voucher_active(state, "money_tree"):
        return MONEY_TREE_CAP
    if voucher_active(state, "seed_money"):
        return SEED_MONEY_CAP
    return BASE_INTEREST_CAP


def most_played_hand(state: RunState) -> HandType | None:
    """The hand played most this run. Ties go to the higher hand in the hierarchy (the order of
    HandType). None when no hand has been played yet."""
    counts = state.hand_play_counts
    if not counts:
        return None
    top = max(counts.values())
    tied = [hand for hand, n in counts.items() if n == top]
    return max(tied, key=lambda hand: list(HandType).index(hand))


def telescope_planet(state: RunState, store: ContentStore) -> str | None:
    """With Telescope, the planet id a Celestial pack must contain: the one for the most played
    hand. None when Telescope is not owned, or no hand has been played yet."""
    if not voucher_active(state, "telescope"):
        return None
    hand = most_played_hand(state)
    if hand is None:
        return None
    for planet_id in store.planets:
        if store.planets[planet_id].hand == hand.value:
            return planet_id
    return None


def observatory_mult(state: RunState, store: ContentStore, hand_type: HandType) -> float:
    """Observatory: each planet card in the consumable area multiplies the score of its own hand
    by X1.5. Returns 1.0 when the voucher is not owned or no such planet is held."""
    if not voucher_active(state, "observatory"):
        return 1.0
    held = sum(
        1
        for item_id in state.consumables
        if item_id in store.planets and store.planets[item_id].hand == hand_type.value
    )
    return OBSERVATORY_X**held


def spectral_replace_chance(state: RunState) -> float:
    """Omen Globe: the chance that each card of an Arcana pack is a Spectral card instead of a
    Tarot. Zero without the voucher."""
    return OMEN_GLOBE_SPECTRAL_CHANCE if voucher_active(state, "omen_globe") else 0.0


def _lower_ante(state: RunState, store: ContentStore) -> RunState:
    """-1 Ante, never below 1. The boss does not change (wiki, Hieroglyph: "the Boss Blind doesn't
    change after Hieroglyph is purchased"); a reroll gives a new one. The wiki also allows Ante 0
    (see docs/mechanism_questions.md, Q36): not modelled, since antes.yaml starts at 1."""
    if state.ante <= 1:
        return state
    return replace(state, ante=state.ante - 1)


def purchase_voucher(state: RunState, store: ContentStore, voucher_id: str) -> RunState:
    """Record the voucher and apply its permanent rule change, if it has one.

    A base voucher can be bought once per run (Blank can repeat). An upgraded voucher needs its
    base owned and its unlock met; unlock progress is not tracked yet, so it is refused.
    """
    voucher = store.vouchers[voucher_id]
    if voucher.tier == "upgraded":
        if voucher.upgrade_of is None:
            raise RuntimeError("invariant: voucher.upgrade_of is None")
        if voucher.upgrade_of not in state.vouchers:
            raise ValueError(f"{voucher.name} needs {voucher.upgrade_of} first")
        raise ValueError(f"{voucher.name} is locked: unlock progress is not tracked yet")
    if voucher_id in state.vouchers and voucher_id != "blank":
        raise ValueError(f"{voucher.name} is already owned")
    rules = state.rules
    change = _RULE_CHANGES.get(voucher_id)
    if change is not None:
        rules = change(rules)
    state = replace(state, rules=rules, vouchers=state.vouchers | {voucher_id})
    if voucher_id in _ANTE_LOWERING:
        state = _lower_ante(state, store)
    return state
