"""Joker hook plumbing: build the context the hooks read, fire them, apply the result.

Split from engine.py. `apply_fire` is the one place a hook run changes the world (money, jokers,
consumables, deck cards, hand levels).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from balatro import shop
from balatro.cards import Card, Deck
from balatro.consumables import (
    create_random_tarot,
    shift_hand_level,
)
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, HandType
from balatro.joker_classes import random_jokers
from balatro.jokers import (
    RANDOM_TAROT,
    Effect,
    FireResult,
    JokerBase,
    JokerContext,
    PassiveMods,
    active_jokers,
    bind_jokers,
    fire,
    joker_slots_total,
    make_joker,
    passive_total,
)
from balatro.state import RunState, consumable_bonuses, consumable_capacity, consumable_negatives


def _joker_ctx(
    state: RunState,
    store: ContentStore,
    *,
    hand_type: HandType | None = None,
    contained: frozenset[HandType] = frozenset(),
    is_final_hand: bool = False,
    hands_left: int | None = None,
    boss_triggered: bool = False,
) -> JokerContext:
    """The snapshot the joker hooks read. Outside a round the round fields are zero. For a
    played hand, pass its type, the types its cards contain, and whether it is the round's last
    hand. Run hand counts are read as they stand; _play adds the hand being scored."""
    r = state.round
    passive = _passive_mods(state, store)
    counts = dict(state.hand_play_counts)
    return JokerContext(
        hands_left=(r.hands_left if r is not None else 0) if hands_left is None else hands_left,
        discards_left=r.discards_left if r is not None else 0,
        ante=state.ante,
        joker_count=len(state.jokers),
        hand_type=hand_type,
        contained=contained,
        is_final_hand=is_final_hand,
        hands_played_run=state.hands_played,
        hand_counts=counts,
        round_hand_types=frozenset(r.hand_types) if r is not None else frozenset(),
        pareidolia=passive.pareidolia,
        showman=passive.showman,
        gros_michel_extinct=state.gros_michel_extinct,
        splash=passive.splash,
        smeared=passive.smeared,
        empty_slots=max(0, joker_slots_total(state.rules.joker_slots, state.jokers)
                        - len(state.jokers)),
        is_boss=r is not None and r.blind.kind is BlindKind.BOSS,
        money=state.money,
        jokers=state.jokers,
        sell_values=shop.sell_values(state, store),
        full_deck=state.deck_cards,
        deck_start_size=state.deck_start_size,
        deck_remaining=len(r.deck) if r is not None else 0,
        hand_size=r.hand_size if r is not None else 0,
        blinds_skipped=state.skipped_blinds,
        discards_used=r.discards_used if r is not None else 0,
        round_rank=r.round_rank if r is not None else None,
        round_hand=r.round_hand if r is not None else None,
        round_suit=r.round_suit if r is not None else None,
        boss_triggered=boss_triggered,
        odds_doubled=passive.odds_doubled,
        # Baseball Card (rarity of each owned joker), Perkeo (held consumables), Satellite.
        owned_rarities=tuple(store.jokers[j.id].rarity or "" for j in state.jokers),
        consumables=state.consumables,
        planets_used=len(state.planets_used),
    )


def _rolled(state: RunState, ctx: JokerContext) -> tuple[RunState, JokerContext]:
    """Start a group of joker hooks: draw its roll seed from the effect stream, and thread the
    stream's new state back into the run. Every hook group calls this once (random_jokers.py)."""
    seed, rng = random_jokers.next_seed(state.rng, state.ante)
    return replace(state, rng=rng), replace(ctx, roll_seed=seed)


def _passive_mods(state: RunState, store: ContentStore) -> PassiveMods:
    """Standing modifiers from the owned, live jokers. Debuffed jokers do nothing."""
    ctx = _joker_ctx_static(state, store)
    return passive_total(active_jokers(bind_jokers(state.jokers, store), store), ctx)


def _joker_ctx_static(state: RunState, store: ContentStore) -> JokerContext:
    """A context for passive reads, with no hand and no round."""
    return JokerContext(
        hands_left=0,
        discards_left=0,
        ante=state.ante,
        joker_count=len(state.jokers),
        empty_slots=max(0, joker_slots_total(state.rules.joker_slots, state.jokers)
                        - len(state.jokers)),
        jokers=state.jokers,
        sell_values=shop.sell_values(state, store),
        full_deck=state.deck_cards,
        deck_start_size=state.deck_start_size,
        money=state.money,
    )


def _without_card(cards: tuple[Card, ...], card: Card) -> tuple[Card, ...]:
    """The cards with the first copy of `card` removed. Round-only flags (debuffed, face down)
    are ignored, since the deck holds the plain card."""
    target = replace(card, debuffed=False, face_down=False)
    for index, existing in enumerate(cards):
        if replace(existing, debuffed=False, face_down=False) == target:
            return cards[:index] + cards[index + 1 :]
    return cards


def apply_fire(state: RunState, store: ContentStore, result: FireResult) -> RunState:
    """Apply a hook run's world changes: its money, the surviving jokers, created jokers and
    consumables (each only if there is room), cards added to or removed from the deck, and hand
    level-ups. A created joker or consumable is dropped when its slots are full."""
    if "gros_michel" in result.extinct_ids:
        state = replace(state, gros_michel_extinct=True)
    for hand_type in result.upgraded_hands:
        state = shift_hand_level(state, store, hand_type, 1)
    jokers = list(result.jokers)
    for joker_id in result.created_jokers:
        if len(jokers) < joker_slots_total(state.rules.joker_slots, jokers):
            jokers.append(make_joker(joker_id))
    consumables = list(state.consumables)
    random_tarots = 0  # created after the rest, by the engine's own draw (RANDOM_TAROT)
    for item in result.created_consumables:
        if item == RANDOM_TAROT:
            random_tarots += 1
        elif len(consumables) < consumable_capacity(state):
            consumables.append(item)
    # Perkeo: a Negative copy is added with no room check and gives its own slot.
    negative = consumable_negatives(state) + (False,) * (len(consumables) - len(state.consumables))
    negative += (True,) * len(result.negative_consumables)
    consumables.extend(result.negative_consumables)
    # Gift Card: every consumable gains the sell dollars (missing entries count as 0).
    sell_bonus = state.consumable_sell_bonus
    if result.sell_all:
        padded = consumable_bonuses(state) + (0,) * (len(consumables) - len(state.consumables))
        sell_bonus = tuple(extra + result.sell_all for extra in padded)
    deck_cards = state.deck_cards + result.added_cards
    # A copy of a card the Pillar has marked this ante is marked too (DNA; wiki, The_Pillar).
    plains = tuple(replace(c, debuffed=False, face_down=False) for c in result.added_cards)
    marked = tuple(c for c in plains if c in state.ante_played)
    if marked:
        state = replace(state, ante_played=state.ante_played + marked)
    round_state = state.round
    if round_state is not None and result.added_cards:
        # Added cards go on top of the draw pile, so a draw after this step (DNA) takes them.
        round_state = replace(
            round_state, deck=Deck(tuple(result.added_cards) + round_state.deck.cards)
        )
    if result.added_to_hand:  # Certificate: in the hand and in the run's deck, not the draw pile
        deck_cards = deck_cards + result.added_to_hand
        if round_state is not None:
            round_state = replace(round_state, hand=round_state.hand + result.added_to_hand)
    destroyed: list[Card] = []  # each card object once, even if two jokers destroy it
    for card in result.destroyed_cards:
        if not any(card is seen for seen in destroyed):
            destroyed.append(card)
    for card in destroyed:
        deck_cards = _without_card(deck_cards, card)
        if round_state is not None:
            round_state = replace(
                round_state, discard_pile=_without_card(round_state.discard_pile, card)
            )
    if round_state is not None and result.hands_added:  # Burglar
        round_state = replace(round_state, hands_left=round_state.hands_left + result.hands_added)
    if round_state is not None and result.discards_lost:  # Burglar
        round_state = replace(round_state, discards_left=0)
    out = replace(
        state,
        money=state.money + result.money,
        jokers=tuple(jokers),
        consumables=tuple(consumables),
        consumable_sell_bonus=sell_bonus,
        consumable_negative=negative,
        deck_cards=deck_cards,
        round=round_state,
    )
    for _ in range(random_tarots):  # each only if a slot is free; draws from the run's stream
        out = create_random_tarot(out, store)
    if result.added_cards:  # a deck-growth event for listeners (Hologram)
        grew = _joker_ctx(out, store)
        count = len(result.added_cards)
        out = apply_fire(
            out, store, fire(out.jokers, store, lambda joker: joker.on_cards_added(grew, count))
        )
    if destroyed:  # Canio and other listeners for destroyed face cards
        out = _fire_destroyed(out, store, tuple(destroyed))
    return out


def _fire_destroyed(
    state: RunState, store: ContentStore, cards: tuple[Card, ...], *, by_spectral: bool = False
) -> RunState:
    """Tell the owned jokers that these playing cards were destroyed, one card at a time
    (Canio gains for each destroyed face card). Callers pass the cards already removed."""
    ctx = replace(_joker_ctx(state, store), destroyed_by_spectral=by_spectral)
    for card in cards:

        def hook(joker: JokerBase, card: Card = card) -> Effect | None:
            return joker.on_card_destroyed(ctx, card)

        state = apply_fire(state, store, fire(state.jokers, store, hook))
    return state


def fire_event(
    state: RunState,
    store: ContentStore,
    hook: Callable[[JokerBase, JokerContext], Effect | None],
) -> RunState:
    """Run one event hook over the owned jokers and apply the result. Used for consumable use,
    pack skips, rerolls, sales and boss defeats. A joker's money is paid at once."""
    state, ctx = _rolled(state, _joker_ctx(state, store))
    result = fire(state.jokers, store, lambda joker: hook(joker, ctx))
    return apply_fire(state, store, result)


def _joker_round_end(
    state: RunState, store: ContentStore
) -> tuple[RunState, list[tuple[str, int]]]:
    state, ctx = _rolled(state, _joker_ctx(state, store))
    result = fire(state.jokers, store, lambda joker: joker.on_round_end(ctx))
    return apply_fire(state, store, result), list(result.entries)
