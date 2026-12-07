"""Legal actions: every complete action valid in a state (the action mask for RL).

Split from engine.py. Enumeration only; applying an action is `engine.step`.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import combinations

from balatro import (
    blinds,
    bosses,
    consumables,
    packs,
    shop,
)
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
from balatro.content.loader import load_content
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, Phase
from balatro.state import RunState

MAX_SELECTION = 5
_TERMINAL = frozenset({Phase.WON, Phase.LOST})


@lru_cache(maxsize=1)
def _default_store() -> ContentStore:
    """Content for legal_actions() when the caller does not pass a store."""
    return load_content()


def legal_actions(state: RunState, store: ContentStore | None = None) -> tuple[Action, ...]:
    """All complete actions in the current state. Used for action masking in RL.

    `store` supplies content (which consumables exist, their targets). Omit it to use the
    bundled content."""
    if state.phase in _TERMINAL:
        return ()
    if store is None:
        store = _default_store()
    if state.pack is not None:  # the pack overlay hides everything else
        return _pack_actions(state, store)
    phase_actions: tuple[Action, ...]
    if state.phase is Phase.BLIND_SELECT:
        phase_actions = _blind_select_actions(state)
    elif state.phase is Phase.PLAYING:
        phase_actions = _playing_actions(state, store)
    else:  # Phase.SHOP
        phase_actions = _shop_actions(state, store)
    return phase_actions + _reorder_actions(state)


def _consumable_actions(state: RunState, store: ContentStore) -> tuple[Action, ...]:
    """UseConsumable for every usable consumable, with each valid target selection."""
    actions: list[Action] = []
    hand_size = len(state.round.hand) if state.round is not None else 0
    for slot, item in enumerate(state.consumables):
        for targets in consumables.target_options(state, store, item, hand_size):
            actions.append(UseConsumable(slot, targets))
    return tuple(actions)


def _blind_select_actions(state: RunState) -> tuple[Action, ...]:
    actions: list[Action] = [SelectBlind(skip=False)]
    if state.next_blind is not BlindKind.BOSS:  # the boss is never skipped
        actions.append(SelectBlind(skip=True))
    if blinds.can_reroll_boss(state):
        actions.append(RerollBoss())
    return tuple(actions)


def _playing_actions(state: RunState, store: ContentStore) -> tuple[Action, ...]:
    if state.round is None:
        return ()
    r = state.round
    sizes = tuple(range(1, min(MAX_SELECTION, len(r.hand)) + 1))
    selections = [sel for size in sizes for sel in combinations(range(len(r.hand)), size)]
    forced = bosses.forced_index(state)  # Cerulean Bell: every play and discard holds this card
    if forced is not None:
        selections = [sel for sel in selections if forced in sel]
    actions: list[Action] = []
    if r.hands_left > 0:
        actions.extend(PlayCards(sel) for sel in selections)  # void plays score 0 (bosses)
    if r.discards_left > 0:
        actions.extend(Discard(sel) for sel in selections)
    if bosses.boss_id(state) == "verdant_leaf" and not r.verdant_cleared:
        # Verdant Leaf: selling a Joker in the blind lifts the debuff (the only sale allowed here)
        actions.extend(
            SellJoker(slot)
            for slot, joker in enumerate(state.jokers)
            if "eternal" not in joker.stickers
        )
    elif r.blind.boss_id is not None and not r.boss_disabled:
        # Luchador: selling it in a boss blind disables that boss (special_jokers.after_sale).
        actions.extend(
            SellJoker(slot)
            for slot, joker in enumerate(state.jokers)
            if joker.id == "luchador" and "eternal" not in joker.stickers
        )
    actions.extend(_consumable_actions(state, store))
    return tuple(actions)


def _shop_actions(state: RunState, store: ContentStore) -> tuple[Action, ...]:
    actions: list[Action] = [LeaveShop()]
    shop_state = state.shop
    if shop_state is not None:
        for slot, offer in enumerate(shop_state.offers):
            if offer is None:
                continue
            if offer.kind == "pack":
                if shop.can_pay(state, shop.offer_price(state, offer, store), store):
                    actions.append(OpenPack(slot))
            elif shop.can_buy(state, offer, store):
                actions.append(BuyOffer(slot))
        if shop.can_pay(state, shop_state.reroll_cost, store):
            actions.append(Reroll())
    actions.extend(
        SellJoker(slot)
        for slot, joker in enumerate(state.jokers)
        if "eternal" not in joker.stickers
    )
    actions.extend(SellConsumable(slot) for slot in range(len(state.consumables)))
    # The shop has no hand, so only consumables with no hand targets (planets, The Hermit...)
    # are usable here.
    actions.extend(_consumable_actions(state, store))
    return tuple(actions)


def _pack_actions(state: RunState, store: ContentStore) -> tuple[Action, ...]:
    pack = state.pack
    if pack is None:
        raise RuntimeError("invariant: pack is None")
    actions: list[Action] = []
    for choice_index, choice in enumerate(pack.choices):
        if choice.kind in ("tarot", "spectral"):
            view = state if state.round is not None else packs.hand_view(state)
            hand_size = len(view.round.hand) if view.round is not None else 0
            options = consumables.target_options(view, store, choice.item_id, hand_size)
            actions.extend(PickPackItem(choice_index, targets) for targets in options)
        elif packs.can_pick(state, choice):
            actions.append(PickPackItem(choice_index))
    actions.append(SkipPack())
    return tuple(actions)


def _reorder_actions(state: RunState) -> tuple[Action, ...]:
    actions: list[Action] = [
        MoveJoker(src, dst)
        for src in range(len(state.jokers))
        for dst in range(len(state.jokers))
        if src != dst
    ]
    actions.extend(
        MoveConsumable(src, dst)
        for src in range(len(state.consumables))
        for dst in range(len(state.consumables))
        if src != dst
    )
    return tuple(actions)
