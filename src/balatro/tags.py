"""Skip tags: what a skip gives, and when each part of it takes effect. Data: data/tags.yaml.

A tag is gained when its blind is skipped (engine._skip_blind). gain_tag then applies it:

  now            applied at once: tag.economy, tag.speed, tag.handy, tag.garbage, tag.boss_reroll,
                 tag.top_up (up to 2 Common Jokers), tag.orbital (a hand gains 3 levels)
  next_tag       kept until the next tag is gained, then that tag is applied twice and this one
                 is used up: tag.double (a Double Tag is never copied)
  next_round     kept until the next round starts: tag.juggle (+3 hand size, taken in start_round)
  boss_defeated  kept until a boss blind is won: tag.investment ($25, paid in investment_stage)
  next_shop      kept until the next shop is entered, then applied to that shop (enter_shop):
                 tag.coupon, tag.d6, tag.voucher, the pack tags (a free pack of that kind), and
                 the joker tags (a free joker of a rarity, or a free edition joker)

A held tag whose shop part cannot apply yet stays held (a joker tag waits until a shop has an
eligible joker). Gain_tag is the one entry point for a tag: a skip, a Double Tag copy, and the
Diet Cola and Anaglyph effects (when written) all use it.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from balatro import blinds, consumables, modifiers, screens, shop
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, HandType
from balatro.jokers import joker_slots_total, joker_slots_used, make_joker
from balatro.rng import stream_key
from balatro.state import Offer, RunState, ShopState

Entry = tuple[str, int]

ECONOMY_MAX_GAIN = 40  # Economy Tag: doubles money, gaining at most this much
SPEED_PER_SKIP = 5  # Speed Tag: per skipped blind this run
JUGGLE_HAND_SIZE = 3  # Juggle Tag: extra hand size in the next round
INVESTMENT_PAY = 25  # Investment Tag: paid when the boss blind is won
TOP_UP_JOKERS = 2  # Top-up Tag: up to this many Common Jokers, if there is room
ORBITAL_LEVELS = 3  # Orbital Tag: levels gained by one random poker hand

DOUBLE = "tag.double"
JUGGLE = "tag.juggle"
INVESTMENT = "tag.investment"
COUPON = "tag.coupon"
D6 = "tag.d6"
VOUCHER = "tag.voucher"
TOP_UP = "tag.top_up"
ORBITAL = "tag.orbital"

# Pack tags: effect -> the pack id (packs.yaml) given free in the next shop.
PACK_TAGS = {
    "tag.pack.standard_mega": "standard_mega",
    "tag.pack.arcana_mega": "arcana_mega",
    "tag.pack.celestial_mega": "celestial_mega",
    "tag.pack.buffoon_mega": "buffoon_mega",
    "tag.pack.spectral": "spectral_normal",
}
# Joker tags: effect -> the rarity of the free joker in the next shop.
FREE_JOKER_TAGS = {
    "tag.free_joker.uncommon": "uncommon",
    "tag.free_joker.rare": "rare",
}
# Edition joker tags: effect -> the edition of the next base-edition joker in the shop.
FREE_EDITION_TAGS = {
    "tag.free_edition_joker.negative": "negative",
    "tag.free_edition_joker.foil": "foil",
    "tag.free_edition_joker.holographic": "holographic",
    "tag.free_edition_joker.polychrome": "polychrome",
}


def draw_tag(state: RunState, store: ContentStore) -> tuple[str, RunState]:
    """Draw the tag for a skip: each tag this ante can offer has the same chance."""
    eligible = sorted(t.id for t in store.tags.values() if t.min_ante <= max(state.ante, 1))
    if not eligible:
        raise ValueError(f"no tag is offered in ante {state.ante}")
    index, rng = state.rng.draw_index(stream_key("tags", ante=state.ante), len(eligible))
    return eligible[index], replace(state, rng=rng)


def gain_tag(state: RunState, store: ContentStore, tag_id: str) -> RunState:
    """Take a tag. A pending Double Tag copies it (and is used up), unless the tag is Double."""
    tag = store.tags[tag_id]
    copies = [tag_id]
    held = list(state.tags)
    double = next((i for i, t in enumerate(held) if store.tags[t].effect == DOUBLE), None)
    if tag.effect != DOUBLE and double is not None:
        del held[double]
        state = replace(state, tags=tuple(held))
        copies.append(tag_id)
    for copy in copies:
        state = _apply(state, store, copy)
    return state


def _apply(state: RunState, store: ContentStore, tag_id: str) -> RunState:
    effect = store.tags[tag_id].effect
    handler = _NOW.get(effect)
    if handler is None:
        return replace(state, tags=state.tags + (tag_id,))
    return handler(state, store)


def _economy(state: RunState, store: ContentStore) -> RunState:
    gain = min(max(state.money, 0), ECONOMY_MAX_GAIN)
    return replace(state, money=state.money + gain)


def _speed(state: RunState, store: ContentStore) -> RunState:
    return replace(state, money=state.money + SPEED_PER_SKIP * state.skipped_blinds)


def _handy(state: RunState, store: ContentStore) -> RunState:
    return replace(state, money=state.money + state.hands_played)


def _garbage(state: RunState, store: ContentStore) -> RunState:
    return replace(state, money=state.money + state.unused_discards)


def _boss_reroll(state: RunState, store: ContentStore) -> RunState:
    return blinds.reroll_boss(state, store, paid=False)


def _has_joker_room(state: RunState) -> bool:
    return joker_slots_used(state.jokers) < joker_slots_total(state.rules.joker_slots, state.jokers)


def _top_up(state: RunState, store: ContentStore) -> RunState:
    """Up to two Common Jokers, drawn like shop jokers (uniform, implemented ones only)."""
    key = stream_key("tags", ante=state.ante)
    for _ in range(TOP_UP_JOKERS):
        if not _has_joker_room(state):
            break
        owned = {joker.id for joker in state.jokers}
        pool = [
            jid
            for jid in shop.joker_pool(store, "common", owned, extinct=state.gros_michel_extinct)
            if shop.joker_implemented(store, jid)
        ]
        if not pool:
            break
        index, rng = state.rng.draw_index(key, len(pool))
        jid = pool[index]
        state = replace(state, rng=rng)
        edition, stickers, state = modifiers.roll_joker(state, store, key, jid)
        impl = store.jokers[jid].impl
        if impl is None:
            raise RuntimeError("invariant: impl is None")
        joker = make_joker(impl, edition=edition, stickers=stickers)
        state = replace(state, jokers=state.jokers + (joker,))
    return state


def _orbital(state: RunState, store: ContentStore) -> RunState:
    """Levels up one poker hand, drawn uniformly from all hand types."""
    hand_types = list(HandType)
    index, rng = state.rng.draw_index(stream_key("tags", ante=state.ante), len(hand_types))
    state = replace(state, rng=rng)
    return consumables.shift_hand_level(state, store, hand_types[index], ORBITAL_LEVELS)


_NOW = {
    "tag.economy": _economy,
    "tag.speed": _speed,
    "tag.handy": _handy,
    "tag.garbage": _garbage,
    "tag.boss_reroll": _boss_reroll,
    TOP_UP: _top_up,
    ORBITAL: _orbital,
}


# --- shop entry ----------------------------------------------------------------------------
# A handler takes the state with the shop generated and returns the changed state, or None when
# the tag cannot apply to this shop (then it stays held for the next one).

ShopHandler = Callable[[RunState, ContentStore], RunState | None]


def _coupon(state: RunState, store: ContentStore) -> RunState:
    """Initial cards and booster packs are free. Vouchers are not part of this."""
    shop_state = _require(state)
    offers = tuple(
        replace(o, free=True) if o is not None and o.kind != "voucher" else o
        for o in shop_state.offers
    )
    return replace(state, shop=replace(shop_state, offers=offers))


def _d6(state: RunState, store: ContentStore) -> RunState:
    """The first reroll costs $0 (later rerolls go up by the usual increase)."""
    shop_state = _require(state)
    return replace(state, shop=replace(shop_state, reroll_cost=0))


def _voucher(state: RunState, store: ContentStore) -> RunState:
    """One extra free voucher, after the shop's own offers. It survives a reroll."""
    shop_state = _require(state)
    offer, state = shop._draw_voucher(state, store)
    offer = replace(offer, free=True)
    return replace(state, shop=replace(shop_state, offers=shop_state.offers + (offer,)))


def _pack(pack_id: str) -> ShopHandler:
    def handler(state: RunState, store: ContentStore) -> RunState:
        shop_state = _require(state)
        offer = Offer("pack", pack_id, store.packs[pack_id].cost, free=True)
        return replace(state, shop=replace(shop_state, offers=shop_state.offers + (offer,)))

    return handler


def _free_joker(rarity: str) -> ShopHandler:
    def handler(state: RunState, store: ContentStore) -> RunState | None:
        shop_state = _require(state)
        on_screen = {joker.id for joker in state.jokers} | {
            o.item_id for o in shop_state.offers if o is not None and o.kind == "joker"
        }
        pool = [
            jid
            for jid in shop.joker_pool(store, rarity, on_screen, extinct=state.gros_michel_extinct)
            if shop.joker_implemented(store, jid)
        ]
        if not pool:
            return None
        key = stream_key("tags", ante=state.ante)
        index, rng = state.rng.draw_index(key, len(pool))
        jid = pool[index]
        state = replace(state, rng=rng)
        edition, stickers, state = modifiers.roll_joker(state, store, key, jid)
        offer = Offer(
            "joker",
            jid,
            modifiers.list_price(store, jid, edition, stickers),
            True,
            edition=edition,
            stickers=stickers,
            free=True,
        )
        # Slot 0 is a random card slot, so a reroll replaces this offer like any other.
        offers = (offer,) + shop_state.offers[1:]
        return replace(state, shop=replace(shop_state, offers=offers))

    return handler


def _free_edition(edition: str) -> ShopHandler:
    def handler(state: RunState, store: ContentStore) -> RunState | None:
        shop_state = _require(state)
        for slot, offer in enumerate(shop_state.offers):
            if offer is None or offer.kind != "joker" or offer.edition != "base":
                continue
            if not offer.implemented:
                continue
            changed = Offer(
                "joker",
                offer.item_id,
                modifiers.list_price(store, offer.item_id, edition, offer.stickers),
                True,
                edition=edition,
                stickers=offer.stickers,
                free=True,
            )
            offers = shop_state.offers[:slot] + (changed,) + shop_state.offers[slot + 1 :]
            return replace(state, shop=replace(shop_state, offers=offers))
        return None  # no base-edition joker in this shop: the tag waits

    return handler


def _require(state: RunState) -> ShopState:
    if state.shop is None:
        raise ValueError("shop tags apply only once the shop is generated")
    return state.shop


_AT_SHOP: dict[str, ShopHandler] = {
    COUPON: _coupon,
    D6: _d6,
    VOUCHER: _voucher,
    **{effect: _pack(pack_id) for effect, pack_id in PACK_TAGS.items()},
    **{effect: _free_joker(rarity) for effect, rarity in FREE_JOKER_TAGS.items()},
    **{effect: _free_edition(edition) for effect, edition in FREE_EDITION_TAGS.items()},
}


def enter_shop(state: RunState, store: ContentStore) -> RunState:
    """Entering SHOP: generate the offers, then apply the held shop tags in the order gained.

    A tag that does not apply to this shop (no base-edition joker, no eligible joker of its
    rarity) stays in RunState.tags for a later shop.
    """
    state = shop.generate_shop(state, store)
    remaining: list[str] = []
    for tag_id in state.tags:
        handler = _AT_SHOP.get(store.tags[tag_id].effect)
        applied = handler(state, store) if handler is not None else None
        if applied is None:
            remaining.append(tag_id)
        else:
            state = applied
    return replace(state, tags=tuple(remaining))


def take(state: RunState, store: ContentStore, effect: str) -> tuple[RunState, int]:
    """Remove every held tag with this effect. Returns the new state and how many were taken."""
    kept = tuple(t for t in state.tags if store.tags[t].effect != effect)
    return replace(state, tags=kept), len(state.tags) - len(kept)


def round_start_hand_size(state: RunState, store: ContentStore) -> tuple[RunState, int]:
    """Juggle Tags held at a round's start add hand size for that round, then are used up."""
    state, count = take(state, store, JUGGLE)
    return state, count * JUGGLE_HAND_SIZE


def investment_stage(state: RunState, store: ContentStore) -> tuple[RunState, list[Entry]]:
    """Round-end stage: after a boss blind is won, every held Investment Tag pays out."""
    if state.round is None or state.round.blind.kind is not BlindKind.BOSS:
        return state, []
    state, count = take(state, store, INVESTMENT)
    if count == 0:
        return state, []
    amount = count * INVESTMENT_PAY
    times = "" if count == 1 else f" x{count}"
    label = screens.cash_out_text("investment", {"times": times})
    return replace(state, money=state.money + amount), [(label, amount)]


# Every effect this module applies (immediately, on the next tag, or at shop entry). The loader
# warns about each tag effect that is not in this set.
IMPLEMENTED_EFFECTS = frozenset(
    {
        "tag.economy",
        "tag.speed",
        "tag.handy",
        "tag.garbage",
        "tag.boss_reroll",
        DOUBLE,
        JUGGLE,
        INVESTMENT,
        *_NOW,
        *_AT_SHOP,
    }
)
