"""Public entry points and the main loop. The engine is a set of pure functions over RunState.

Entry points:
    new_run(seed, store, rules)        start a run at the first blind select (small blind)
    legal_actions(state)               every complete action valid now (action mask for RL)
    step(state, store, action)         validate, run the action's handler, then settle the loop

The loop is a phase state machine (design.md section 14):

    BLIND_SELECT --SelectBlind--> PLAYING --round won--> SHOP --LeaveShop--> BLIND_SELECT
                                      |                    (a boss win moves the ante up)
                                      +--hands or cards out--> LOST
    boss win in the final ante --> WON

Two rules sit above the phase:
  - Pack overlay: while RunState.pack is set, only pack actions are legal. The phase stays SHOP.
  - Reordering (MoveJoker, MoveConsumable) is legal in every non-terminal phase.

Round end runs in `_finish_round`. Its economy stages go in `_ROUND_END_STAGES`, in order.

Every action type is enumerated by legal_actions where its rules allow it. Consumables are
enumerated with their hand targets (see consumables.target_options). Joker effects that are not
written yet are never legal.

Blind select offers SelectBlind(skip=False), SelectBlind(skip=True) for a small or big blind
(its tag comes from tags.py), and RerollBoss when a voucher allows it (blinds.py). The boss of
each ante is named when the ante starts, so the boss blind is known before it is played.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

from balatro import (
    blinds,
    bosses,
    consumables,
    decks,
    economy,
    packs,
    screens,
    shop,
    stickers,
    tags,
    unlocks,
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
from balatro.cards import Card, replace_first
from balatro.consumables import (
    blue_seal_planets,
    purple_seal_tarots,
    shift_hand_level,
)
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, Phase
from balatro.hands import contained_hands, evaluate
from balatro.joker_classes import scaling_jokers, special_jokers
from balatro.joker_classes.round_end_jokers import Matador
from balatro.joker_events import (
    _fire_destroyed,
    _joker_ctx,
    _joker_round_end,
    _passive_mods,
    _rolled,
    apply_fire,
    fire_event,
)
from balatro.jokers import (
    FireResult,
    JokerBase,
    active_jokers,
    apply_updates,
    bind_jokers,
    fire,
)
from balatro.legal import (  # noqa: F401  (re-exported: the public API and tests use engine.*)
    _TERMINAL,
    MAX_SELECTION,
    _playing_actions,
    legal_actions,
)
from balatro.run_setup import (  # noqa: F401  (re-exported, as above)
    _BLIND_INDEX,
    BLUE_STAKE_LEVEL,
    eval_rules_for,
    initial_hand_levels,
    new_run,
    refresh_round_choices,
    start_round,
)
from balatro.scoring import ScoreBreakdown, score_hand
from balatro.state import RunState, consumable_bonuses, consumable_negatives
from balatro.vouchers import observatory_mult

# The public API. Names moved to legal.py, run_setup.py and joker_events.py stay importable here.
__all__ = [
    "MAX_SELECTION",
    "StepResult",
    "apply_fire",
    "eval_rules_for",
    "fire_event",
    "initial_hand_levels",
    "legal_actions",
    "new_run",
    "start_round",
    "step",
]

_NEXT_BLIND = {BlindKind.SMALL: BlindKind.BIG, BlindKind.BIG: BlindKind.BOSS}


@dataclass(frozen=True, slots=True)
class StepResult:
    state: RunState
    reward: float
    done: bool
    info: dict[str, Any] = field(default_factory=dict)


# A stage takes the state at round end (round still set) and returns the updated state.
RoundEndStage = Callable[[RunState, ContentStore], tuple[RunState, list[tuple[str, int]]]]




# --- stepping ------------------------------------------------------------------------------


def step(state: RunState, store: ContentStore, action: Action) -> StepResult:
    """Apply one action, then settle the loop. Raises ValueError if the action is not legal."""
    # A play's order is the player's: the cards trigger in the order given, so the order does not
    # have to be the sorted one that legal_actions lists.
    checked = (
        PlayCards(tuple(sorted(action.indices))) if isinstance(action, PlayCards) else action
    )
    if checked not in legal_actions(state, store):
        raise ValueError(f"illegal action {action!r} in phase {state.phase.value}")
    handler = _HANDLERS[type(action)]
    result = _settle(handler(state, store, action), store)
    new_state = unlocks.track(state, action, result.state)
    if new_state.round is None:  # a joker bought in the shop gets its pick at once
        new_state = refresh_round_choices(
            new_state, store, ante=new_state.ante, blind=_BLIND_INDEX[new_state.next_blind],
            redraw=False,
        )
    return replace(result, state=new_state)



# Round-end economy, run in order when a blind is won. Before the cash out, in _settle: Rental
# (stickers.py) and Gold cards. Then the cash out: interest (capped by Seed Money / Money Tree),
# the blind reward, tags, unused hands, and the jokers' round-end hooks. Interest runs first in the
# cash out, so it is paid on the money held after Rental and Gold cards, and nothing else.
_ROUND_END_STAGES: tuple[RoundEndStage, ...] = (
    economy.interest,
    economy.blind_reward,
    tags.investment_stage,
    economy.unused_hands,
    _joker_round_end,
)


def _settle(result: StepResult, store: ContentStore) -> StepResult:
    """Resolve round end after any action: a won round moves on, lost hands end the round.
    Rental and Gold cards are settled before the cash out: their entries go into
    info["before_cash_out"]. A won round's cash-out entries go into info["cash_out"]."""
    s = result.state
    info = result.info
    if (
        s.phase is Phase.PLAYING
        and s.round is not None
        and s.round.chips_scored < s.round.blind.target_chips
        and (s.round.hands_left == 0 or not s.round.hand)
    ):
        s = scaling_jokers.prevent_death(s, store)  # Mr. Bones: a lost round can be won instead
    if s.phase is Phase.PLAYING and s.round is not None:
        r = s.round
        if r.chips_scored >= r.blind.target_chips:
            s = blue_seal_planets(s, store)
            s, rental = stickers.round_end(s, store)
            s, gold = economy.gold_cards(s, store)
            s, entries = _finish_round(s, store, won=True)
            info = {**info, "before_cash_out": rental + gold, "cash_out": entries}
        elif r.hands_left == 0 or not r.hand:
            s, _ = _finish_round(s, store, won=False)
    return StepResult(s, result.reward, s.phase in _TERMINAL, info)


def _finish_round(
    state: RunState, store: ContentStore, *, won: bool
) -> tuple[RunState, list[tuple[str, int]]]:
    if not won:
        return replace(state, phase=Phase.LOST), []  # keeps round, so the loss can be inspected
    entries: list[tuple[str, int]] = []
    for stage in _ROUND_END_STAGES:
        state, stage_entries = stage(state, store)
        entries.extend(stage_entries)
    # Printed in the order of templates/cash_out.txt, whatever order the stages paid in.
    entries = [entries[i] for i in screens.cash_out_order([label for label, _ in entries])]
    # To Do List, Mail-In Rebate and Castle change their pick at the end of the round.
    state = refresh_round_choices(
        state, store, ante=state.ante, blind=_BLIND_INDEX[state.round.blind.kind], redraw=True
    ) if state.round is not None else state
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    kind = state.round.blind.kind
    if kind is BlindKind.BOSS:
        state = fire_event(state, store, lambda j, c: j.on_boss_defeated(c))
        state = decks.boss_defeated(state, store)  # Anaglyph: a Double Tag
        if state.ante >= state.rules.max_ante:
            return replace(state, phase=Phase.WON), entries
        next_blind, next_ante = BlindKind.SMALL, state.ante + 1
    else:
        next_blind, next_ante = _NEXT_BLIND[kind], state.ante
    state = replace(
        state,
        phase=Phase.SHOP,
        round=None,
        ante=next_ante,
        next_blind=next_blind,
        shops_visited=state.shops_visited + 1,
    )
    if kind is BlindKind.BOSS:  # a new ante: its boss is drawn now
        state = blinds.assign_boss(state, store)
    return tags.enter_shop(state, store), entries  # generates the shop, then applies shop tags


# --- handlers: one per action type ---------------------------------------------------------


def _select_blind(state: RunState, store: ContentStore, action: SelectBlind) -> StepResult:
    if action.skip:
        return _skip_blind(state, store)
    new_state = start_round(state, store, state.next_blind)
    new_state, ctx = _rolled(new_state, _joker_ctx(new_state, store))
    result = fire(new_state.jokers, store, lambda joker: joker.on_blind_select(ctx))
    before = len(new_state.deck_cards)
    new_state = apply_fire(new_state, store, result)
    if new_state.round is not None and len(new_state.deck_cards) > before:
        # Cards added at blind select (Marble Joker) escape Verdant Leaf's debuff.
        added = new_state.deck_cards[before:]
        new_state = replace(new_state, round=replace(new_state.round, verdant_exempt=added))
    return StepResult(new_state, 0.0, False, {"blind": state.next_blind.value})


def _skip_blind(state: RunState, store: ContentStore) -> StepResult:
    """Skip the small or big blind: no round, no shop. Its tag is drawn and gained (tags.py),
    and the next blind is the one after it. Skipping the big blind leads to the boss."""
    skipped = state.next_blind
    tag_id, state = tags.draw_tag(state, store)
    state = replace(
        state,
        skipped_blinds=state.skipped_blinds + 1,
        next_blind=_NEXT_BLIND[skipped],
    )
    state = tags.gain_tag(state, store, tag_id)
    return StepResult(state, 0.0, False, {"skipped": skipped.value, "tag": tag_id})


def _reroll_boss(state: RunState, store: ContentStore, action: RerollBoss) -> StepResult:
    return StepResult(blinds.reroll_boss(state, store, paid=True), 0.0, False, {})


def _play(state: RunState, store: ContentStore, action: PlayCards) -> StepResult:
    r = state.round
    if r is None:
        raise RuntimeError("invariant: r is None")
    played = [r.hand[i] for i in action.indices]
    remaining = _without(r.hand, action.indices)

    bound = bind_jokers(state.jokers, store)
    live_jokers = active_jokers(bound, store)
    eval_rules = eval_rules_for(live_jokers)
    hand = evaluate(played, eval_rules)
    if _passive_mods(state, store).splash:  # Splash: every played card scores
        hand = replace(hand, scoring_indices=tuple(range(len(played))))
    counts = dict(state.hand_play_counts)
    counts[hand.hand_type] = counts.get(hand.hand_type, 0) + 1
    ctx = _joker_ctx(
        state,
        store,
        hand_type=hand.hand_type,
        contained=contained_hands(played, eval_rules),
        is_final_hand=r.hands_left - 1 == 0,
        hands_left=r.hands_left - 1,
        boss_triggered=bosses.matador_triggered(
            state, store, tuple(played), hand.hand_type, hand.scoring_indices
        ),
    )
    ctx = replace(
        ctx,
        hand_counts=counts,
        hands_played_run=state.hands_played + 1,
        held=tuple(remaining),
        scoring=tuple(played[i] for i in hand.scoring_indices),
    )
    state, ctx = _rolled(state, ctx)  # this hand's rolls (random_jokers.py)
    # Space Joker and the like: levels gained before the hand scores, so it scores at the new level.
    upgrades = sum(joker.upgrades_played_hand(ctx) for joker in live_jokers)
    if upgrades:
        state = shift_hand_level(state, store, hand.hand_type, upgrades)
    breakdown = score_hand(
        played,
        hand,
        bosses.scoring_levels(state),
        bosses.scoring_jokers(state, bound),
        ctx,
        store,
        held=remaining,
        balance_chips_mult=state.rules.balance_chips_mult,
        consumable_x_mult=observatory_mult(state, store, hand.hand_type),
    )

    void = bosses.void_play(state, hand.hand_type, len(played))
    total = 0 if void else breakdown.total
    # A void play scores nothing, but Matador still pays: the wiki counts non-scoring hands as a
    # trigger (Matador page). Other joker money needs a scoring hand.
    money_earned = _void_money(live_jokers, ctx.boss_triggered) if void else breakdown.money
    joker_updates = () if void else breakdown.joker_updates
    chips = r.chips_scored + total
    new_round = replace(
        r,
        hand=remaining,
        discard_pile=r.discard_pile + tuple(played),
        hands_left=r.hands_left - 1,
        chips_scored=chips,
    )

    # Scoring money (Gold seal) goes to run money immediately.
    new_state = replace(
        state,
        round=new_round,
        money=state.money + money_earned,
        jokers=apply_updates(state.jokers, joker_updates),
        played_hands=state.played_hands | {hand.hand_type},
        hands_played=state.hands_played + 1,
    )
    if not void:  # permanent card edits, and cards and consumables made by this hand's jokers
        new_state = _apply_scoring_changes(new_state, store, breakdown, played)
        new_state = _break_glass(new_state, store, breakdown, played)
    new_state = bosses.record_played(new_state, tuple(played), hand.hand_type)
    new_state = bosses.after_play(new_state, store, tuple(played), hand.hand_type)

    # The Hook discards two random cards before the refill (they do not use a discard).
    if new_state.round is None:
        raise RuntimeError("invariant: new_state.round is None")
    hooked, new_state = bosses.hook_discards(new_state, new_state.round.hand)
    if new_state.round is None:
        raise RuntimeError("invariant: new_state.round is None")
    hand_now = _without(new_state.round.hand, hooked)
    vacated = set(action.indices)
    if len(new_state.round.hand) == len(remaining):
        # Original positions of the hooked cards: they sit in the hand left after the play.
        kept_positions = [i for i in range(len(r.hand)) if i not in vacated]
        vacated |= {kept_positions[j] for j in hooked}
    else:  # a joker changed the hand: no stable positions, so the refill is appended
        vacated = set()
    if hooked:
        gone = tuple(new_state.round.hand[i] for i in hooked)
        new_state = replace(
            new_state,
            round=replace(new_state.round, discard_pile=new_state.round.discard_pile + gone),
        )
        new_state = purple_seal_tarots(new_state, store, gone)
        # Hook discards count as discarded cards for jokers (Ramen), in one discard action.
        new_state, hook_ctx = _rolled(new_state, _joker_ctx(new_state, store))
        hook_ctx = replace(hook_ctx, forced_discard=True)
        hook_result = fire(
            new_state.jokers, store, lambda joker: joker.on_discard(hook_ctx, list(gone))
        )
        new_state = apply_fire(new_state, store, hook_result)
    new_state = _draw_into_hand(
        new_state,
        store,
        hand_now,
        r.hand_size - len(hand_now),
        after_play=True,
        slots=(r.hand, vacated) if vacated else None,
    )
    new_state = bosses.ensure_forced(new_state)  # Cerulean Bell: a new forced card if it was played
    if not void:  # jokers that create or destroy after the hand (Sixth Sense, Seance, ...)
        resolved = fire(new_state.jokers, store, lambda joker: joker.on_hand_resolved(ctx, played))
        new_state = apply_fire(new_state, store, resolved)

    target = r.blind.target_chips
    info = {
        "hand_type": breakdown.hand_type.value,
        "score": total,
        "chips_scored": chips,
        "target_chips": target,
        "steps": breakdown.steps,
        "held": remaining,
    }
    return StepResult(new_state, reward=total / target, done=False, info={**info, "void": void})


def _break_glass(
    state: RunState, store: ContentStore, breakdown: ScoreBreakdown, played: Sequence[Card]
) -> RunState:
    """Glass cards that broke after the hand leave the run's deck and the round's discard pile.
    apply_fire then runs each owned joker's on_card_destroyed hook once per card (Glass Joker)."""
    if not breakdown.glass_breaks:
        return state
    edited = dict(breakdown.card_changes)  # the card as it is in the deck after its edits
    broken = tuple(edited.get(i, played[i]) for i in breakdown.glass_breaks)
    return apply_fire(
        state, store, FireResult(jokers=state.jokers, money=0, entries=(), destroyed_cards=broken)
    )


def _apply_scoring_changes(
    state: RunState, store: ContentStore, breakdown: ScoreBreakdown, played: Sequence[Card]
) -> RunState:
    """Permanent card edits from scoring (Hiker's bonus, Midas Mask's Gold) go to the run's deck,
    replacing the played card's copy there. Created consumables and added cards (8 Ball, DNA)
    go through apply_fire."""
    deck_cards = state.deck_cards
    for index, edited in breakdown.card_changes:
        deck_cards = replace_first(deck_cards, played[index], edited)
    state = replace(state, deck_cards=deck_cards)
    result = FireResult(
        jokers=state.jokers,
        money=0,
        entries=(),
        created_consumables=breakdown.created_consumables,
        added_cards=breakdown.added_cards,
    )
    return apply_fire(state, store, result)


def _fill_slots(
    original: tuple[Card, ...], vacated: set[int], dealt: tuple[Card, ...]
) -> tuple[Card, ...]:
    """The hand with each new card in the slot a played or discarded card left, leftmost first.
    Cards that were not played keep their positions. Extra new cards go at the end; slots left
    empty (the deck ran out) close up."""
    new = iter(dealt)
    out: list[Card] = []
    for i, card in enumerate(original):
        if i not in vacated:
            out.append(card)
        elif (fresh := next(new, None)) is not None:
            out.append(fresh)
    out.extend(new)
    return tuple(out)


def _draw_into_hand(
    state: RunState,
    store: ContentStore,
    hand: tuple[Card, ...],
    count: int,
    *,
    after_play: bool,
    slots: tuple[tuple[Card, ...], set[int]] | None = None,
) -> RunState:
    """Draw from the round's deck into `hand`. The Serpent draws after a play or a discard; The Fish
    makes the cards drawn after a play face down (`after_play`). With `slots` (the hand before the
    action and the positions it vacated) the new cards fill those positions; without it they are
    added at the end."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    count = bosses.draws_after_play(state, count)
    drawn, deck = state.round.deck.draw(max(0, count))
    dealt, state = bosses.deal(
        state,
        drawn,
        first_hand=False,
        after_play=after_play,
        odds_doubled=_passive_mods(state, store).odds_doubled,
    )
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    new_hand = _fill_slots(slots[0], slots[1], dealt) if slots else hand + dealt
    return replace(state, round=replace(state.round, deck=deck, hand=new_hand))


def _discard(state: RunState, store: ContentStore, action: Discard) -> StepResult:
    r = state.round
    if r is None:
        raise RuntimeError("invariant: r is None")
    discarded: tuple[Card, ...] = tuple(r.hand[i] for i in action.indices)
    remaining = _without(r.hand, action.indices)
    new_round = replace(
        r,
        hand=remaining,
        discard_pile=r.discard_pile + discarded,
        discards_left=r.discards_left - 1,
        discards_used=r.discards_used + 1,
    )
    new_state = _draw_into_hand(
        replace(state, round=new_round),
        store,
        remaining,
        len(discarded),
        after_play=False,
        slots=(r.hand, set(action.indices)),
    )
    new_state = bosses.ensure_forced(new_state)  # Cerulean Bell: new forced card if it was thrown
    new_state = purple_seal_tarots(new_state, store, discarded)
    new_state, ctx = _rolled(new_state, _joker_ctx(new_state, store))
    result = fire(new_state.jokers, store, lambda joker: joker.on_discard(ctx, list(discarded)))
    new_state = apply_fire(new_state, store, result)
    return StepResult(new_state, reward=0.0, done=False, info={"discarded": len(discarded)})


def _leave_shop(state: RunState, store: ContentStore, action: LeaveShop) -> StepResult:
    left = replace(state, phase=Phase.BLIND_SELECT, shop=None)
    if any(joker.id == "perkeo" for joker in state.jokers):  # Perkeo: at the end of the shop
        left = fire_event(left, store, lambda j, c: j.on_shop_leave(c))
    return StepResult(left, 0.0, False, {})


def _buy(state: RunState, store: ContentStore, action: BuyOffer) -> StepResult:
    return StepResult(shop.buy(state, store, action.slot), 0.0, False, {})


def _sell_joker(state: RunState, store: ContentStore, action: SellJoker) -> StepResult:
    sold = bosses.joker_sold(shop.sell_joker(state, store, action.slot))  # Verdant Leaf
    sold_instance = state.jokers[action.slot]
    new_state = fire_event(sold, store, lambda j, c: j.on_sell(c, "joker"))
    # Invisible Joker duplicates a joker when it is sold (scaling_jokers.duplicate_on_sell).
    new_state = scaling_jokers.duplicate_on_sell(new_state, store, sold_instance)
    # Diet Cola (a Double Tag) and Luchador (disables the boss). A sold joker has no hooks.
    was_disabled = state.round is not None and state.round.disabled_joker == action.slot
    copied = bind_jokers(state.jokers, store)[action.slot]  # what a copier was copying
    new_state = special_jokers.after_sale(
        new_state,
        store,
        sold_instance,
        was_disabled_slot=was_disabled,
        copied_id=copied.id if copied.is_copy else None,
    )
    return StepResult(new_state, 0.0, False, {})


def _sell_consumable(state: RunState, store: ContentStore, action: SellConsumable) -> StepResult:
    sold = shop.sell_consumable(state, store, action.slot)
    new_state = fire_event(sold, store, lambda j, c: j.on_sell(c, "consumable"))
    return StepResult(new_state, 0.0, False, {})


def _reroll(state: RunState, store: ContentStore, action: Reroll) -> StepResult:
    new_state = shop.reroll(state, store)
    new_state = fire_event(new_state, store, lambda j, c: j.on_reroll(c))
    return StepResult(new_state, 0.0, False, {})


def _open_pack(state: RunState, store: ContentStore, action: OpenPack) -> StepResult:
    new_state = packs.open_pack(state, store, action.slot)
    new_state = fire_event(new_state, store, lambda j, c: j.on_pack_opened(c))  # Hallucination
    return StepResult(new_state, 0.0, False, {})


def _pick_pack_item(state: RunState, store: ContentStore, action: PickPackItem) -> StepResult:
    if state.pack is None:
        raise RuntimeError("invariant: state.pack is None")
    choice = state.pack.choices[action.choice]
    hanged: tuple[Card, ...] = ()
    if (
        choice.kind == "tarot"
        and consumables.effect_of(store, choice.item_id) == "tarot.destroy_cards"
    ):
        source = state.round.hand if state.round is not None else state.pack.hand
        hanged = tuple(source[i] for i in action.targets)
    before = _hand_of(state)
    spectral = False
    new_state = packs.pick_pack_item(state, store, action.choice, action.targets)
    if choice.kind == "spectral" and _destroys_random(consumables.effect_of(store, choice.item_id)):
        hanged = _vanished(before, new_state)
        spectral = True
    if hanged:
        new_state = _fire_destroyed(new_state, store, hanged, by_spectral=spectral)
    if choice.kind in ("tarot", "planet", "spectral"):
        kind = choice.kind
        new_state = fire_event(new_state, store, lambda j, c: j.on_consumable_used(c, kind))
    return StepResult(new_state, 0.0, False, {})


def _skip_pack(state: RunState, store: ContentStore, action: SkipPack) -> StepResult:
    new_state = packs.skip_pack(state, store)
    new_state = fire_event(new_state, store, lambda j, c: j.on_pack_skipped(c))
    return StepResult(new_state, 0.0, False, {})


def _destroys_random(effect: str) -> bool:
    """Familiar, Grim, Incantation and Immolate destroy random hand cards (Canio counts them)."""
    return effect.startswith("spectral.destroy_random_add") or effect == (
        "spectral.destroy_five_random_gain_20"
    )


def _hand_of(state: RunState) -> tuple[Card, ...]:
    """The cards a consumable acts on: the round's hand, else the open pack's hand."""
    if state.round is not None:
        return state.round.hand
    return state.pack.hand if state.pack is not None else ()


def _vanished(before: tuple[Card, ...], state: RunState) -> tuple[Card, ...]:
    """Hand cards (by identity) that a consumable removed from the hand."""
    after = _hand_of(state)
    return tuple(c for c in before if not any(c is n for n in after))


def _use_consumable(state: RunState, store: ContentStore, action: UseConsumable) -> StepResult:
    item = state.consumables[action.slot]
    kind = consumables.kind_of(store, item).value
    # The Hanged Man destroys the targeted hand cards (Canio counts the face cards among them).
    hanged: tuple[Card, ...] = ()
    if state.round is not None and consumables.effect_of(store, item) == "tarot.destroy_cards":
        hanged = tuple(state.round.hand[i] for i in action.targets)
    before = _hand_of(state)
    spectral = False
    new_state = consumables.use_from_slot(state, store, action.slot, action.targets)
    if _destroys_random(consumables.effect_of(store, item)):
        hanged = _vanished(before, new_state)
        spectral = True
    if hanged:
        new_state = _fire_destroyed(new_state, store, hanged, by_spectral=spectral)
    new_state = fire_event(new_state, store, lambda j, c: j.on_consumable_used(c, kind))
    return StepResult(new_state, 0.0, False, {"used": item})


def _move_joker(state: RunState, store: ContentStore, action: MoveJoker) -> StepResult:
    jokers = _move(state.jokers, action.src, action.dst)
    return StepResult(replace(state, jokers=jokers), 0.0, False, {})


def _move_consumable(state: RunState, store: ContentStore, action: MoveConsumable) -> StepResult:
    consumables = _move(state.consumables, action.src, action.dst)
    bonus = _move(consumable_bonuses(state), action.src, action.dst)
    flags = _move(consumable_negatives(state), action.src, action.dst)
    return StepResult(
        replace(state, consumables=consumables, consumable_sell_bonus=bonus,
                consumable_negative=flags),
        0.0,
        False,
        {},
    )


Handler = Callable[[RunState, ContentStore, Any], StepResult]

_HANDLERS: dict[type, Handler] = {
    SelectBlind: _select_blind,
    RerollBoss: _reroll_boss,
    PlayCards: _play,
    Discard: _discard,
    LeaveShop: _leave_shop,
    BuyOffer: _buy,
    SellJoker: _sell_joker,
    SellConsumable: _sell_consumable,
    Reroll: _reroll,
    OpenPack: _open_pack,
    PickPackItem: _pick_pack_item,
    SkipPack: _skip_pack,
    UseConsumable: _use_consumable,
    MoveJoker: _move_joker,
    MoveConsumable: _move_consumable,
}


# --- helpers -------------------------------------------------------------------------------


def _void_money(jokers: Sequence[JokerBase], boss_triggered: bool) -> int:
    """Money from a void play (a hand the blind forbids). Only Matador pays: $8 for each owned
    copy when the blind's ability was triggered (wiki, Matador)."""
    if not boss_triggered:
        return 0
    return sum(Matador.PAYOUT for joker in jokers if joker.id == "matador")


def _without(hand: tuple[Card, ...], indices: Sequence[int]) -> tuple[Card, ...]:
    drop = set(indices)
    return tuple(card for i, card in enumerate(hand) if i not in drop)


T = TypeVar("T")


def _move(items: tuple[T, ...], src: int, dst: int) -> tuple[T, ...]:
    """Remove the item at `src`, then insert it at `dst` in the shortened list."""
    kept = list(items)
    item = kept.pop(src)
    kept.insert(dst, item)
    return tuple(kept)
