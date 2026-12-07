"""Why an action is not legal now, in words. The engine only says "not legal"; this reads the state
to name the reason (an empty slot, no money, the wrong phase, the wrong number of targets...).
It never decides legality itself: it is asked only after the engine refused an action, and when
it finds no specific reason it falls back to "Not legal now"."""
from __future__ import annotations

from balatro import blinds, bosses, consumables, shop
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
from balatro.cli.render import _item_name, targets_text
from balatro.cli.session import describe
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, Phase
from balatro.jokers import joker_slots_total, joker_slots_used
from balatro.state import RunState

_WHERE = {
    Phase.BLIND_SELECT: "at blind select",
    Phase.PLAYING: "during a blind",
    Phase.SHOP: "in the shop",
}


def run_over(state: RunState) -> str | None:
    if state.phase is Phase.WON:
        return f"The run is over (won at Ante {state.ante}). Start a new one with: new"
    if state.phase is Phase.LOST:
        return f"The run is over (lost at Ante {state.ante}). Start a new one with: new"
    return None


def _name(store: ContentStore, item_id: str) -> str:
    for table in (store.tarots, store.planets, store.spectrals):
        if item_id in table:
            return str(table[item_id].name)
    return item_id


def _joker_room(state: RunState) -> bool:
    return joker_slots_used(state.jokers) < joker_slots_total(state.rules.joker_slots, state.jokers)


def _consumable_reason(
    state: RunState, store: ContentStore, item_id: str, targets: tuple[int, ...], hand: int
) -> str | None:
    """Why a consumable (used from a slot or picked from a pack) can't take these targets."""
    name = _name(store, item_id)
    if not consumables.implemented(store, item_id):
        return f"{name} is not implemented in the engine yet"
    low, high = consumables.target_bounds(store, item_id)
    if high == 0 and targets:
        return f"{name} takes no target cards"
    if high > 0 and hand == 0:
        return f"{name} acts on cards in your hand: use it during a blind"
    if not low <= len(targets) <= high:
        return f"{name} needs {targets_text(low, high)} from your hand, got {len(targets)}"
    bad = [t + 1 for t in targets if not 0 <= t < hand]
    if bad:
        return f"No card at hand position {bad[0]} (the hand has {hand})"
    if len(set(targets)) != len(targets):
        return "A position was given twice"
    effect = consumables.effect_of(store, item_id)
    if effect == "tarot.recreate_last_tarot_or_planet" and state.last_tarot_or_planet is None:
        return f"{name} has nothing to copy yet (no Tarot or Planet used this run)"
    if effect.startswith("tarot.create") or effect == "tarot.recreate_last_tarot_or_planet":
        if not consumables.has_room(state):
            return f"{name} needs a free consumable slot"
    if "joker" in effect and not _joker_room(state):
        return f"{name} needs a free joker slot"
    if effect == "spectral.copy_random_joker_destroy_others" and not state.jokers:
        return f"{name} needs a joker to copy"
    return None


def why_illegal(state: RunState, store: ContentStore, action: Action) -> str:
    """The reason the engine refused `action`, as an error line."""
    over = run_over(state)
    reason = over or _reason(state, store, action)
    return reason or f"Not legal now: {describe(action)}"


def _reason(state: RunState, store: ContentStore, action: Action) -> str | None:  # noqa: C901
    where = _WHERE.get(state.phase, "now")
    r = state.round
    match action:
        case PlayCards() | Discard():
            if r is None:
                return f"Cards are played during a blind; you are {where}"
            if isinstance(action, PlayCards) and r.hands_left <= 0:
                return "No hands left"
            if isinstance(action, Discard) and r.discards_left <= 0:
                return "No discards left"
            forced = bosses.forced_index(state)
            if forced is not None and forced not in action.indices:
                return f"The boss forces card {forced + 1} into every play and discard"
        case SelectBlind(skip=skip):
            if state.phase is not Phase.BLIND_SELECT:
                return f"There is no blind to choose; you are {where}"
            if skip and state.next_blind is BlindKind.BOSS:
                return "The Boss Blind can't be skipped"
        case RerollBoss():
            if state.phase is not Phase.BLIND_SELECT or state.next_blind is not BlindKind.BOSS:
                return "The boss can be rerolled only when the Boss Blind is next"
            if not blinds.voucher_rerolls_left(state):
                return "Rerolling the boss needs Director's Cut (once per ante) or Retcon"
            return f"Rerolling the boss costs ${blinds.REROLL_COST}; you have ${state.money}"
        case BuyOffer(slot) | OpenPack(slot):
            if state.shop is None:
                return f"The shop is closed; you are {where}"
            offers = state.shop.offers
            if not 0 <= slot < len(offers):
                return f"No offer in slot {slot + 1} (the shop has {len(offers)})"
            offer = offers[slot]
            if offer is None:
                return f"Slot {slot + 1} is empty"
            name = _item_name(offer.kind, offer.item_id, store)
            if not offer.implemented:
                return f"{name} is not implemented in the engine yet"
            price = shop.offer_price(state, offer, store)
            if not shop.can_pay(state, price, store):
                return f"{name} costs ${price}; you have ${state.money}"
            if offer.kind == "joker" and offer.edition != "negative" and not _joker_room(state):
                return "No free joker slot. Sell one first: sell <slot>"
            if offer.kind in ("tarot", "planet", "spectral") and not consumables.has_room(state):
                return "No free consumable slot. Use or sell one first: use <slot>, sell c <slot>"
            if offer.kind == "voucher" and offer.item_id in state.vouchers:
                return f"You already own {name}"
        case Reroll() | LeaveShop():
            if state.shop is None:
                return f"The shop is closed; you are {where}"
            if isinstance(action, Reroll):
                cost = state.shop.reroll_cost
                return f"A reroll costs ${cost}; you have ${state.money}"
        case SellJoker(slot):
            if not 0 <= slot < len(state.jokers):
                return f"No joker in slot {slot + 1} (you hold {len(state.jokers)})"
            joker = state.jokers[slot]
            if "eternal" in joker.stickers:
                return f"{store.jokers[joker.id].name} is Eternal and can't be sold"
            if state.phase is Phase.PLAYING:
                return "Jokers can't be sold during a blind"
        case SellConsumable(slot):
            if not 0 <= slot < len(state.consumables):
                return f"No consumable in slot {slot + 1} (you hold {len(state.consumables)})"
            if state.shop is None:
                return f"Consumables are sold in the shop; you are {where}"
        case UseConsumable(slot, targets):
            if not 0 <= slot < len(state.consumables):
                return f"No consumable in slot {slot + 1} (you hold {len(state.consumables)})"
            hand = len(r.hand) if r is not None else 0
            return _consumable_reason(state, store, state.consumables[slot], targets, hand)
        case PickPackItem(choice, targets):
            pack = state.pack
            if pack is None:
                return "No booster pack is open"
            if not 0 <= choice < len(pack.choices):
                return f"No choice {choice + 1} in this pack (it has {len(pack.choices)})"
            item = pack.choices[choice]
            if item.kind in ("tarot", "spectral"):
                hand = len(r.hand) if r is not None else len(pack.hand)
                return _consumable_reason(state, store, item.item_id, targets, hand)
            if targets:
                return "That choice takes no target cards"
            if not item.implemented:
                return "That choice is not implemented in the engine yet"
            if item.kind == "joker" and item.edition != "negative" and not _joker_room(state):
                return "No free joker slot. Skip the pack, or sell a joker after it closes"
        case SkipPack():
            if state.pack is None:
                return f"There is nothing to skip: no pack is open and you are {where}"
        case MoveJoker(src, dst):
            n = len(state.jokers)
            for s in (src, dst):
                if not 0 <= s < n:
                    return f"No joker slot {s + 1} (you hold {n})"
        case MoveConsumable(src, dst):
            n = len(state.consumables)
            for s in (src, dst):
                if not 0 <= s < n:
                    return f"No consumable slot {s + 1} (you hold {n})"
    return None
