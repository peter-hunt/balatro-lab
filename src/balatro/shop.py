"""Shop offers, prices, rerolls, buying and selling. Odds and prices come from shop.yaml,
jokers.yaml, packs.yaml and vouchers.yaml. Reference: docs/shop.md.

Every draw uses RunState.rng, so a shop's draws continue the run's streams. Offers are built
on entering SHOP (generate_shop) and rerolled on request (reroll). Booster packs are opened and
taken from packs.py.

Assumptions (also listed in docs/shop.md):
  - A fresh profile: only jokers whose unlock is "start" are drawn, and only base vouchers.
  - Joker editions and stickers are drawn (modifiers.py). Consumables are never shown with an
    edition.
  - Playing cards are drawn in the shop only with Magic Trick (wiki: $1 each, as often as a
    Tarot card; weight taken as the base Tarot weight). Illusion adds enhancements and editions
    to them, never seals (wiki: the seal bug in v1.0.1o). They are also drawn in Standard packs
    (packs.py). The Spectral weight applies only with the Ghost deck.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

from balatro import modifiers, unlocks, vouchers
from balatro.cards import Card
from balatro.consumables import RANDOM_EDITIONS, planet_unlocked
from balatro.content.registry import ContentStore
from balatro.content.schema import ShopDef
from balatro.enums import Rank, Suit
from balatro.jokers import (
    JOKER_CLASSES,
    NEGATIVE,
    PassiveMods,
    joker_slots_total,
    joker_slots_used,
    make_joker,
    owned_passive,
    sell_half,
)
from balatro.rng import RngState, stream_key
from balatro.state import (
    Offer,
    RunState,
    ShopState,
    consumable_bonuses,
    consumable_capacity,
    consumable_negatives,
)

__all__ = [
    "buy",
    "can_buy",
    "consumable_kinds",
    "generate_shop",
    "offer_price",
    "reroll",
    "reroll_cost_base",
    "sell_consumable",
    "sell_joker",
    "sell_price",
    "sell_value",
    "sell_values",
]

RARITIES = ("common", "uncommon", "rare")
CONSUMABLE_KINDS = frozenset({"tarot", "planet", "spectral"})


def _shop_def(store: ContentStore) -> ShopDef:
    if store.shop is None:
        raise ValueError("shop.yaml is not loaded")
    return store.shop


# --- prices --------------------------------------------------------------------------------


def _round_half_down(x: float) -> int:
    """Round to the nearest whole number, with exact halves going down (8.5 -> 8)."""
    return math.ceil(x - 0.5)


def discount_percent(state: RunState) -> float:
    """Clearance Sale takes 25% off, Liquidation 50% off. Both apply to shop prices."""
    if vouchers.voucher_active(state, "liquidation"):
        return 0.5
    if vouchers.voucher_active(state, "clearance_sale"):
        return 0.75
    return 1.0


def _buy_price(state: RunState, base: int) -> int:
    return max(1, _round_half_down(base * discount_percent(state)))


@lru_cache(maxsize=1)
def _bundled_content() -> ContentStore:
    # Local import: the content loader imports the tag and joker modules, which import this one.
    from balatro.content.loader import load_content

    return load_content()


def _content(store: ContentStore | None) -> ContentStore:
    return store if store is not None else _bundled_content()


def passive_mods(state: RunState, store: ContentStore | None = None) -> PassiveMods:
    """Standing modifiers of the owned jokers (Credit Card, Showman, Astronomer) for the shop."""
    return owned_passive(state.jokers, _content(store))


def offer_price(state: RunState, offer: Offer, store: ContentStore | None = None) -> int:
    """What the player pays for `offer` now, with the current discount vouchers. A shop tag
    that made the offer free (Offer.free, set by tags.enter_shop) makes it $0. Astronomer makes
    Planet cards and Celestial packs $0 (the pack's kind is read from the content store)."""
    if offer.free:
        return 0
    if passive_mods(state, store).astronomer and _astronomer_free(offer, _content(store)):
        return 0
    return _buy_price(state, offer.price)


def _astronomer_free(offer: Offer, store: ContentStore) -> bool:
    if offer.kind == "planet":
        return True
    return offer.kind == "pack" and store.packs[offer.item_id].kind == "celestial"


def debt_floor(state: RunState, store: ContentStore | None = None) -> int:
    """How far below $0 the player may go: $20 for each owned Credit Card (wiki: copies stack),
    else $0. Without a Credit Card, a sale that leaves you in debt blocks every purchase."""
    return 20 * passive_mods(state, store).credit_cards


def can_pay(state: RunState, amount: int, store: ContentStore | None = None) -> bool:
    """Whether the player can pay `amount` without going below the debt floor."""
    return state.money - amount >= -debt_floor(state, store)


@dataclass(frozen=True, slots=True)
class SellPrice:
    """How a joker's sell value is built, step by step (see sell_price)."""

    list_price: int  # cost + edition cost (Rental: $1), before discounts
    discounted: int  # after Clearance Sale or Liquidation, rounded half down
    half: int  # half of discounted, rounded down, at least $1
    bonus: int  # sell bonus: Egg, Gift Card, ... added after the discount
    total: int  # what selling pays


def sell_price(state: RunState, store: ContentStore, slot: int) -> SellPrice:
    """The sell price of the joker in `slot`, with each step kept for display. Selling pays half
    the joker's current shop price (discounts included, so Liquidation halves it), rounded down,
    at least $1, plus the sell bonus, which ignores discounts."""
    joker = state.jokers[slot]
    price = modifiers.list_price(store, joker.id, joker.edition, joker.stickers)
    discounted = _buy_price(state, price)
    half = sell_half(discounted)
    return SellPrice(price, discounted, half, joker.sell_bonus, half + joker.sell_bonus)


def sell_value(state: RunState, store: ContentStore, slot: int) -> int:
    """What selling the joker in `slot` pays now (sell_price)."""
    return sell_price(state, store, slot).total


def sell_values(state: RunState, store: ContentStore) -> tuple[int, ...]:
    """The sell value of every owned joker, in slot order. The engine gives these to the jokers'
    hooks (Swashbuckler, Ceremonial Dagger), so they match what selling would pay."""
    return tuple(sell_value(state, store, slot) for slot in range(len(state.jokers)))


def reroll_cost_base(state: RunState, store: ContentStore) -> int:
    """Start cost of a reroll in a new shop: $5, less $2 for Reroll Surplus and $2 more for Glut."""
    base = _shop_def(store).reroll_base_cost
    if vouchers.voucher_active(state, "reroll_surplus"):
        base -= 2
    if vouchers.voucher_active(state, "reroll_glut"):
        base -= 2
    return max(0, base)


# --- odds and pools ------------------------------------------------------------------------


def random_slot_count(state: RunState, store: ContentStore) -> int:
    """Random card slots: the base count, plus one for each of Overstock and Overstock Plus."""
    count = _shop_def(store).random_slots
    if vouchers.voucher_active(state, "overstock"):
        count += 1
    if vouchers.voucher_active(state, "overstock_plus"):
        count += 1
    return count


def _card_weights(state: RunState, store: ContentStore) -> list[tuple[str, float]]:
    s = _shop_def(store)
    if vouchers.voucher_active(state, "tarot_tycoon"):
        tarot = s.tarot_tycoon_weight
    elif vouchers.voucher_active(state, "tarot_merchant"):
        tarot = s.tarot_merchant_weight
    else:
        tarot = float(s.tarot_weight)
    if vouchers.voucher_active(state, "planet_tycoon"):
        planet = s.planet_tycoon_weight
    elif vouchers.voucher_active(state, "planet_merchant"):
        planet = s.planet_merchant_weight
    else:
        planet = float(s.planet_weight)
    weights: list[tuple[str, float]] = [
        ("joker", float(s.joker_weight)),
        ("tarot", tarot),
        ("planet", planet),
    ]
    if state.deck_id == "ghost":
        weights.append(("spectral", float(s.spectral_weight_ghost)))
    if vouchers.voucher_active(state, "magic_trick"):
        weights.append(("playing_card", float(s.tarot_weight)))
    return weights


def rarity_weights(store: ContentStore) -> list[float]:
    s = _shop_def(store)
    return [float(s.common_weight), float(s.uncommon_weight), float(s.rare_weight)]


def joker_implemented(store: ContentStore, joker_id: str) -> bool:
    """A joker can be bought or picked only once its class is written."""
    impl = store.jokers[joker_id].impl
    return impl is not None and impl in JOKER_CLASSES


def joker_pool(
    store: ContentStore, rarity: str, excluded: set[str], *, extinct: bool = False
) -> list[str]:
    """Jokers of this rarity a fresh profile can draw, minus ones already on screen. Gros Michel
    leaves the pool once it has gone extinct, and Cavendish only enters then (wiki, Gros_Michel)."""
    gated = {"gros_michel"} if extinct else {"cavendish"}
    return [
        jid
        for jid in store.jokers
        if store.jokers[jid].unlock == "start"
        and store.jokers[jid].rarity == rarity
        and store.jokers[jid].cost is not None
        and jid not in excluded
        and jid not in gated
    ]


def draw_joker(state: RunState, store: ContentStore, excluded: set[str]) -> tuple[str, RunState]:
    """Draw a joker id by rarity, then uniformly within the rarity.

    Jokers already on screen (owned or offered) are excluded. When a rarity has none left, the
    draw falls back to the plain Joker, as the wiki describes.
    """
    key = stream_key("shop", ante=state.ante)
    rng = state.rng
    index, rng = rng.draw_weighted(key, rarity_weights(store))
    rarity = RARITIES[index]
    pool = joker_pool(store, rarity, excluded, extinct=state.gros_michel_extinct)
    if not pool:
        return "joker", replace(state, rng=rng)
    choice, rng = rng.draw_index(key, len(pool))
    return pool[choice], replace(state, rng=rng)


def _on_screen_jokers(state: RunState, shop_jokers: set[str], store: ContentStore) -> set[str]:
    """Jokers a draw must not repeat: owned and already offered. Showman lifts this (wiki)."""
    if passive_mods(state, store).showman:
        return set()
    return {joker.id for joker in state.jokers} | shop_jokers


NEGATIVE_EXTRA_COST = 5  # wiki, Negative: +$5 to the price of the card
MAGIC_TRICK_COST = 1  # wiki, Magic Trick: each playing card in the shop costs $1


def _chance(rng: RngState, key: str, pct: float) -> tuple[bool, RngState]:
    """One draw: True with probability pct / 100."""
    index, rng = rng.draw_weighted(key, [100.0 - pct, pct])
    return index == 1, rng


def _roll_shop_card(state: RunState, store: ContentStore, key: str) -> tuple[Card, RunState]:
    """A playing card for the shop (Magic Trick). Rank and suit are uniform. Illusion adds an
    enhancement (about 40%) and an edition (about 20%); it never adds a seal (wiki: the v1.0.1o
    bug). Hone and Glow Up do not change these odds (wiki, Illusion). The percentages are the
    Standard pack ones in shop.yaml, which match the wiki's Illusion figures."""
    s = _shop_def(store)
    rng = state.rng
    rank_index, rng = rng.draw_index(key, len(Rank))
    suit_index, rng = rng.draw_index(key, len(Suit))
    enhancement = edition = None
    if vouchers.voucher_active(state, "illusion"):
        has, rng = _chance(rng, key, s.pack_card_enhance_pct)
        if has:
            ids = list(store.enhancements)
            index, rng = rng.draw_index(key, len(ids))
            enhancement = ids[index]
        has, rng = _chance(rng, key, s.pack_card_edition_pct)
        if has:
            index, rng = rng.draw_index(key, len(RANDOM_EDITIONS))
            edition = RANDOM_EDITIONS[index]
    card = Card(
        list(Rank)[rank_index], list(Suit)[suit_index], enhancement=enhancement, edition=edition
    )
    return card, replace(state, rng=rng)


def _draw_random_card(
    state: RunState, store: ContentStore, shop_jokers: set[str]
) -> tuple[Offer, RunState]:
    s = _shop_def(store)
    key = stream_key("shop", ante=state.ante)
    weights = _card_weights(state, store)
    index, rng = state.rng.draw_weighted(key, [w for _, w in weights])
    kind = weights[index][0]
    state = replace(state, rng=rng)
    if kind == "joker":
        jid, state = draw_joker(state, store, _on_screen_jokers(state, shop_jokers, store))
        edition, stickers, state = modifiers.roll_joker(state, store, key, jid)
        price = modifiers.list_price(store, jid, edition, stickers)
        offer = Offer(
            "joker",
            jid,
            price,
            joker_implemented(store, jid),
            edition=edition,
            stickers=stickers,
        )
        return offer, state
    if kind == "playing_card":
        card, state = _roll_shop_card(state, store, key)
        return Offer("playing_card", "playing_card", MAGIC_TRICK_COST, card=card), state
    if kind == "tarot":
        ids = list(store.tarots)
        cost = s.tarot_cost
    elif kind == "planet":
        ids = [pid for pid in store.planets if planet_unlocked(state, store.planets[pid])]
        cost = s.planet_cost
    else:
        ids = list(store.spectrals)
        cost = s.spectral_cost
    if not ids:  # cannot happen: the planets without requires_played are always available
        raise ValueError(f"no {kind} card is available")
    choice, rng = state.rng.draw_index(key, len(ids))
    return Offer(kind, ids[choice], cost), replace(state, rng=rng)


def _draw_pack(
    state: RunState, store: ContentStore, first_shop_slot: bool
) -> tuple[Offer, RunState]:
    if first_shop_slot and state.shops_visited == 1:
        return Offer("pack", "buffoon_normal", store.packs["buffoon_normal"].cost), state
    key = stream_key("shop", ante=state.ante)
    pack_ids = list(store.packs)
    index, rng = state.rng.draw_weighted(key, [store.packs[p].weight for p in pack_ids])
    pack = store.packs[pack_ids[index]]
    return Offer("pack", pack.id, pack.cost), replace(state, rng=rng)


def _draw_voucher(state: RunState, store: ContentStore) -> tuple[Offer, RunState]:
    """A random voucher the run does not own: a base voucher, or an upgraded one whose base is
    owned and whose unlock is met. Blank is the fallback when none is left."""
    pool = [
        vid
        for vid in store.vouchers
        if vid not in state.vouchers
        and (
            store.vouchers[vid].tier == "base"
            or (
                store.vouchers[vid].upgrade_of in state.vouchers
                and unlocks.voucher_unlocked(state, vid)
            )
        )
    ]
    if not pool:
        return Offer("voucher", "blank", _shop_def(store).voucher_cost), state
    key = stream_key("shop", ante=state.ante)
    choice, rng = state.rng.draw_index(key, len(pool))
    return Offer("voucher", pool[choice], _shop_def(store).voucher_cost), replace(state, rng=rng)


# --- generation and reroll -----------------------------------------------------------------


def generate_shop(state: RunState, store: ContentStore) -> RunState:
    """Enter the shop: fill every slot. Returns the state with `shop` set and rng advanced."""
    s = _shop_def(store)
    random_count = random_slot_count(state, store)
    offers: list[Offer | None] = []
    shop_jokers: set[str] = set()
    for _ in range(random_count):
        offer, state = _draw_random_card(state, store, shop_jokers)
        if offer.kind == "joker":
            shop_jokers.add(offer.item_id)
        offers.append(offer)
    for slot in range(s.pack_slots):
        offer, state = _draw_pack(state, store, first_shop_slot=slot == 0)
        offers.append(offer)
    for _ in range(s.voucher_slots):
        offer, state = _draw_voucher(state, store)
        offers.append(offer)
    shop_state = ShopState(
        offers=tuple(offers),
        reroll_cost=reroll_cost_base(state, store),
        random_slots=random_count,
    )
    return replace(state, shop=shop_state)


def reroll(state: RunState, store: ContentStore) -> RunState:
    """Pay the reroll cost and replace the random card slots. Packs and the voucher stay."""
    shop_state = require_shop(state)
    cost = shop_state.reroll_cost
    if not can_pay(state, cost, store):
        raise ValueError(f"reroll costs ${cost}, you have ${state.money}")
    state = replace(state, money=state.money - cost)
    random_count = random_slot_count(state, store)
    fresh: list[Offer | None] = []
    shop_jokers: set[str] = set()
    for _ in range(random_count):
        offer, state = _draw_random_card(state, store, shop_jokers)
        if offer.kind == "joker":
            shop_jokers.add(offer.item_id)
        fresh.append(offer)
    kept = shop_state.offers[shop_state.random_slots :]
    new_shop = ShopState(
        offers=tuple(fresh) + kept,
        reroll_cost=cost + _shop_def(store).reroll_increase,
        random_slots=random_count,
    )
    return replace(state, shop=new_shop)


# --- buying and selling --------------------------------------------------------------------


def require_shop(state: RunState) -> ShopState:
    if state.shop is None:
        raise ValueError("not in the shop")
    return state.shop


def with_slot_cleared(shop_state: ShopState, slot: int) -> ShopState:
    offers = list(shop_state.offers)
    offers[slot] = None
    return replace(shop_state, offers=tuple(offers))


def buy(state: RunState, store: ContentStore, slot: int) -> RunState:
    """Pay and take a non-pack offer: a joker, a consumable, or a voucher.

    Packs go through OpenPack. Fails if the slot is empty, money is short, or there is no room.
    """
    shop_state = require_shop(state)
    if not 0 <= slot < len(shop_state.offers) or shop_state.offers[slot] is None:
        raise ValueError(f"no offer in slot {slot}")
    offer = shop_state.offers[slot]
    if offer is None:
        raise RuntimeError("invariant: offer is None")
    price = offer_price(state, offer, store)
    if not can_pay(state, price, store):
        raise ValueError(f"{offer.item_id} costs ${price}, you have ${state.money}")
    if offer.kind == "pack":
        raise ValueError("packs are opened with OpenPack")
    paid = replace(state, money=state.money - price)
    if offer.kind == "joker":
        if not offer.implemented:
            raise ValueError(f"joker {offer.item_id!r} is not implemented yet")
        if offer.edition != NEGATIVE and joker_slots_used(paid.jokers) >= joker_slots_total(
            paid.rules.joker_slots, paid.jokers
        ):
            raise ValueError("no free joker slot")
        joker_impl = store.jokers[offer.item_id].impl
        if joker_impl is None:
            raise RuntimeError("invariant: joker_impl is None")
        joker = make_joker(joker_impl, edition=offer.edition, stickers=offer.stickers)
        new_state = replace(paid, jokers=paid.jokers + (joker,))
    elif offer.kind in CONSUMABLE_KINDS:
        if len(paid.consumables) >= consumable_capacity(paid):
            raise ValueError("no free consumable slot")
        new_state = replace(paid, consumables=paid.consumables + (offer.item_id,))
    elif offer.kind == "voucher":
        new_state = vouchers.purchase_voucher(paid, store, offer.item_id)
    elif offer.kind == "playing_card":  # Magic Trick: the card joins the run's deck
        if offer.card is None:
            raise RuntimeError("invariant: offer.card is None")
        new_state = replace(paid, deck_cards=paid.deck_cards + (offer.card,))
    else:
        raise ValueError(f"unknown offer kind {offer.kind!r}")
    new_state = replace(new_state, shop=with_slot_cleared(shop_state, slot))
    if offer.kind != "voucher" and vouchers.voucher_active(state, "overstock_plus"):
        new_state = _restock_random(new_state, store)
    return new_state


def _restock_random(state: RunState, store: ContentStore) -> RunState:
    """Overstock Plus: after a purchase, every empty random card slot is filled again. Packs and
    the voucher are not refilled (their slots do not come back until the next visit)."""
    shop_state = require_shop(state)
    shop_jokers = {o.item_id for o in shop_state.offers if o is not None and o.kind == "joker"}
    offers = list(shop_state.offers)
    for slot in range(shop_state.random_slots):
        if offers[slot] is None:
            offer, state = _draw_random_card(state, store, shop_jokers)
            if offer.kind == "joker":
                shop_jokers.add(offer.item_id)
            offers[slot] = offer
    return replace(state, shop=replace(shop_state, offers=tuple(offers)))


def can_buy(state: RunState, offer: Offer, store: ContentStore | None = None) -> bool:
    """Whether `buy` would succeed for this offer now. Needs only the state, for legal_actions."""
    if offer.kind == "pack" or not can_pay(state, offer_price(state, offer, store), store):
        return False
    if offer.kind == "joker":
        if not offer.implemented:
            return False
        if offer.edition == NEGATIVE:  # takes no slot
            return True
        return joker_slots_used(state.jokers) < joker_slots_total(
            state.rules.joker_slots, state.jokers
        )
    if offer.kind in CONSUMABLE_KINDS:
        return len(state.consumables) < consumable_capacity(state)
    if offer.kind == "voucher":
        return offer.item_id == "blank" or offer.item_id not in state.vouchers
    if offer.kind == "playing_card":  # no slot limit
        return offer.card is not None
    return False


def consumable_sell_value(state: RunState, store: ContentStore, slot: int) -> int:
    """Half the consumable's shop price (with discounts), rounded down, at least $1. A Negative
    consumable costs $5 more (wiki, Negative)."""
    item = state.consumables[slot]
    s = _shop_def(store)
    if item in store.tarots:
        base = s.tarot_cost
    elif item in store.planets:
        base = s.planet_cost
    elif item in store.spectrals:
        base = s.spectral_cost
    else:
        raise ValueError(f"unknown consumable {item!r}")
    if consumable_negatives(state)[slot]:
        base += NEGATIVE_EXTRA_COST
    return max(1, _buy_price(state, base) // 2)


def sell_consumable(state: RunState, store: ContentStore, slot: int) -> RunState:
    """Sell the consumable in `slot` for its sell value. It leaves the run."""
    if not 0 <= slot < len(state.consumables):
        raise ValueError(f"no consumable in slot {slot}")
    # Gift Card's extra sell dollars for this consumable are part of its sell price.
    value = consumable_sell_value(state, store, slot) + consumable_bonuses(state)[slot]
    items = state.consumables[:slot] + state.consumables[slot + 1 :]
    bonus = consumable_bonuses(state)
    flags = consumable_negatives(state)
    return replace(
        state,
        money=state.money + value,
        consumables=items,
        consumable_sell_bonus=bonus[:slot] + bonus[slot + 1 :],
        consumable_negative=flags[:slot] + flags[slot + 1 :],
    )


def sell_joker(state: RunState, store: ContentStore, slot: int) -> RunState:
    """Sell the joker in `slot` for its sell value. The joker leaves the run."""
    if not 0 <= slot < len(state.jokers):
        raise ValueError(f"no joker in slot {slot}")
    if "eternal" in state.jokers[slot].stickers:
        raise ValueError("Eternal jokers cannot be sold")
    value = sell_value(state, store, slot)
    jokers = state.jokers[:slot] + state.jokers[slot + 1 :]
    return replace(state, money=state.money + value, jokers=jokers)


def consumable_kinds() -> tuple[str, ...]:
    return tuple(sorted(CONSUMABLE_KINDS))
