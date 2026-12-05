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

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import combinations
from typing import Any

from balatro import (
    blinds,
    bosses,
    consumables,
    decks,
    economy,
    joker_chance,
    joker_mech_c,
    joker_state,
    packs,
    shop,
    stickers,
    tags,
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
from balatro.cards import Card, Deck, replace_first
from balatro.consumables import create_random_tarot, planet_unlocked, shift_hand_level
from balatro.content.loader import load_content
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, HandType, Phase, Rank, Suit
from balatro.hands import EvalRules, contained_hands, evaluate
from balatro.joker_rounds import Matador
from balatro.jokers import (
    RANDOM_TAROT,
    Effect,
    FireResult,
    JokerBase,
    JokerContext,
    PassiveMods,
    active_jokers,
    apply_updates,
    bind_jokers,
    fire,
    joker_slots_total,
    make_joker,
    passive_total,
)
from balatro.rng import RngState, stream_key
from balatro.scoring import HandLevel, ScoreBreakdown, score_hand
from balatro.state import RoundState, RunRules, RunState, consumable_bonuses
from balatro.vouchers import observatory_mult, purchase_voucher

MAX_SELECTION = 5
_BLIND_INDEX = {BlindKind.SMALL: 0, BlindKind.BIG: 1, BlindKind.BOSS: 2}
_NEXT_BLIND = {BlindKind.SMALL: BlindKind.BIG, BlindKind.BIG: BlindKind.BOSS}
_TERMINAL = frozenset({Phase.WON, Phase.LOST})


@lru_cache(maxsize=1)
def _default_store() -> ContentStore:
    """Content for legal_actions() when the caller does not pass a store."""
    return load_content()


@dataclass(frozen=True, slots=True)
class StepResult:
    state: RunState
    reward: float
    done: bool
    info: dict[str, Any] = field(default_factory=dict)


# A stage takes the state at round end (round still set) and returns the updated state.
RoundEndStage = Callable[[RunState, ContentStore], tuple[RunState, list[tuple[str, int]]]]


def new_run(
    seed: int,
    store: ContentStore,
    rules: RunRules | None = None,
    deck: str | None = None,
    stake: str = "white",
) -> RunState:
    """Start a run at ante 1 at the small blind's blind select. `stake` is an id in stakes.yaml.

    `deck` is an id in decks.yaml. None (the default) plays the base rules from rules.yaml with
    the standard 52 cards, which is how runs have always been played here. Pass "red" for the
    game's starting deck. `rules` replaces the base rules before the deck's changes apply."""
    if stake not in store.stakes:
        raise ValueError(f"unknown stake {stake!r}")
    base = rules if rules is not None else RunRules.from_content(store.rules)
    rng = RngState.from_seed(seed)
    if deck is None:
        run_rules, cards = base, Deck.standard().cards
        consumables: tuple[str, ...] = ()
        vouchers: frozenset[str] = frozenset()
    else:
        deck_def = store.decks[deck]
        run_rules = decks.apply_deck_rules(base, deck_def)
        cards, rng = decks.build_deck_cards(deck_def, rng)
        consumables = deck_def.starting_consumables
        vouchers = frozenset()
    if store.stakes[stake].level >= BLUE_STAKE_LEVEL:
        run_rules = replace(run_rules, discards_per_round=run_rules.discards_per_round - 1)
    state = RunState(
        rules=run_rules,
        phase=Phase.BLIND_SELECT,
        ante=1,
        money=run_rules.starting_money,
        rng=rng,
        deck_id=deck,
        stake=stake,
        deck_cards=cards,
        hand_levels=initial_hand_levels(store),
        consumables=consumables,
        vouchers=vouchers,
    )
    if deck is not None:
        # Starting vouchers are bought, so their rule changes (Crystal Ball, Overstock, ...) apply.
        for voucher_id in store.decks[deck].starting_vouchers:
            state = purchase_voucher(state, store, voucher_id)
    state = blinds.assign_boss(state, store)  # the boss of ante 1, drawn before the first blind
    return state  # the first SelectBlind deals the small blind


BLUE_STAKE_LEVEL = 5  # stakes.yaml: -1 discard per round


def initial_hand_levels(store: ContentStore) -> dict[HandType, HandLevel]:
    """Every hand at level 1, using base values from hands.yaml."""
    levels: dict[HandType, HandLevel] = {}
    for hand_id in store.hands:
        hand = store.hands[hand_id]
        levels[HandType(hand_id)] = HandLevel(level=1, chips=hand.base_chips, mult=hand.base_mult)
    return levels


def _castle_suit(state: RunState, kind: BlindKind) -> tuple[RunState, Suit | None]:
    """Castle's suit for this round: drawn at round start, weighted by the suit composition of the
    run's deck (wiki: "chosen proportionally to the suit composition"). Drawn only when Castle is
    owned. With no suited card in the deck it is None (Castle then counts Spades)."""
    if not any(joker.id == "castle" for joker in state.jokers):
        return state, None
    suits = list(Suit)
    weights = [
        float(sum(1 for c in state.deck_cards if c.suit is s and not c.is_stone())) for s in suits
    ]
    if sum(weights) == 0:
        return state, None
    context = {"ante": state.ante, "blind": _BLIND_INDEX[kind]}
    index, rng = state.rng.draw_weighted(stream_key("castle_suit", **context), weights)
    return replace(state, rng=rng), suits[index]


def _round_choices(
    state: RunState, kind: BlindKind, store: ContentStore
) -> tuple[RunState, Rank | None, HandType | None]:
    """Round-chosen values for Mail-In Rebate (a rank, weighted by the run's deck, Ace when the
    deck has none) and To Do List (a poker hand, uniform). Each is drawn from its own stream, and
    only when the joker is owned, so other runs draw nothing extra (Q17: the stream is a choice).
    To Do List draws from the hands a Planet card could show now: a secret hand counts once it
    has been played in the run (wiki; planet_unlocked, the same gate as Planet cards)."""
    owned = {joker.id for joker in state.jokers}
    context = {"ante": state.ante, "blind": _BLIND_INDEX[kind]}
    rng = state.rng
    rank: Rank | None = None
    hand: HandType | None = None
    if "mail_in_rebate" in owned:
        ranks = list(Rank)
        weights = [
            float(sum(1 for c in state.deck_cards if c.rank is r and not c.is_stone()))
            for r in ranks
        ]
        if sum(weights) > 0:
            index, rng = rng.draw_weighted(stream_key("mail_rank", **context), weights)
            rank = ranks[index]
        else:
            rank = Rank.ACE
    if "to_do_list" in owned:
        hands = [
            HandType(store.planets[pid].hand)
            for pid in store.planets
            if planet_unlocked(state, store.planets[pid])
        ]
        index, rng = rng.draw_index(stream_key("to_do_list", **context), len(hands))
        hand = hands[index]
    return replace(state, rng=rng), rank, hand


def start_round(state: RunState, store: ContentStore, kind: BlindKind) -> RunState:
    """Shuffle the deck with this round's stream and deal a full hand."""
    boss_id = state.ante_boss if kind is BlindKind.BOSS else None
    # Chicot: every Boss Blind's effect is off, so the requirement and the boss rules are the
    # standard ones (joker_mech_c.standard_boss_target). The blind keeps its id for the reward.
    boss_off = boss_id is not None and _passive_mods(state, store).bosses_disabled
    if boss_off and boss_id is not None:
        target = int(
            joker_mech_c.standard_boss_target(store, state.ante, state.stake, boss_id)
            * state.rules.blind_size_mult
        )
    else:
        target = int(
            blinds.target_chips(store, state.ante, kind, state.stake, boss_id)
            * state.rules.blind_size_mult
        )
    rule_boss = None if boss_off else boss_id
    blind = blinds.BlindInfo(kind=kind, ante=state.ante, target_chips=target, boss_id=boss_id)
    key = stream_key("shuffle", ante=state.ante, blind=_BLIND_INDEX[kind])
    deck, rng = Deck(state.deck_cards).shuffled(state.rng, key)
    state = replace(state, rng=rng)
    state, juggle_hand_size = tags.round_start_hand_size(state, store)
    passive = _passive_mods(state, store)
    hand_size = (
        state.rules.hand_size + juggle_hand_size + bosses.hand_size_delta(rule_boss)
        + passive.hand_size
    )
    hand, deck = deck.draw(hand_size)
    state, round_rank, round_hand = _round_choices(state, kind, store)
    state, round_suit = _castle_suit(state, kind)
    round_state = RoundState(
        blind=blind,
        deck=deck,
        hand=hand,
        discard_pile=(),
        hands_left=state.rules.hands_per_round + passive.hands,
        discards_left=state.rules.discards_per_round + passive.discards,
        chips_scored=0,
        hand_size=hand_size,
        round_rank=round_rank,
        round_hand=round_hand,
        round_suit=round_suit,
        boss_disabled=boss_off,
    )
    state = replace(
        state,
        phase=Phase.PLAYING,
        round=round_state,
        round_number=state.round_number + 1,
    )
    state = bosses.start_round(state, store)  # Needle, Water, Amber Acorn, Crimson Heart
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    dealt, state = bosses.deal(state, state.round.hand, first_hand=True, after_play=False)
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    state = replace(state, round=replace(state.round, hand=dealt))
    return bosses.ensure_forced(state)  # Cerulean Bell's forced card, from the dealt hand


def eval_rules_for(jokers: Sequence[JokerBase]) -> EvalRules:
    """Start from default detection rules and let each joker modify them, in slot order."""
    rules = EvalRules()
    for joker in jokers:
        rules = joker.modify_eval_rules(rules)
    return rules


# --- legal actions -------------------------------------------------------------------------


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
        # Luchador: selling it in a boss blind disables that boss (joker_mech_c.after_sale).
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
            hand_size = len(state.round.hand) if state.round is not None else 0
            options = consumables.target_options(state, store, choice.item_id, hand_size)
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


# --- stepping ------------------------------------------------------------------------------


def step(state: RunState, store: ContentStore, action: Action) -> StepResult:
    """Apply one action, then settle the loop. Raises ValueError if the action is not legal."""
    if action not in legal_actions(state, store):
        raise ValueError(f"illegal action {action!r} in phase {state.phase.value}")
    handler = _HANDLERS[type(action)]
    return _settle(handler(state, store, action), store)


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
        splash=passive.splash,
        smeared=passive.smeared,
        empty_slots=max(0, joker_slots_total(state.rules.joker_slots, state.jokers)
                        - len(state.jokers)),
        is_boss=r is not None and r.blind.kind is BlindKind.BOSS,
        money=state.money,
        jokers=state.jokers,
        sell_values=shop.sell_values(state, store),
        full_deck=state.deck_cards,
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
    stream's new state back into the run. Every hook group calls this once (joker_chance.py)."""
    seed, rng = joker_chance.next_seed(state.rng, state.ante)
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
        elif len(consumables) < state.rules.consumable_slots:
            consumables.append(item)
    consumables.extend(result.negative_consumables)  # Perkeo: a Negative copy takes no slot
    # Gift Card: every consumable gains the sell dollars (missing entries count as 0).
    sell_bonus = state.consumable_sell_bonus
    if result.sell_all:
        padded = consumable_bonuses(state) + (0,) * (len(consumables) - len(state.consumables))
        sell_bonus = tuple(extra + result.sell_all for extra in padded)
    deck_cards = state.deck_cards + result.added_cards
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


def _fire_destroyed(state: RunState, store: ContentStore, cards: tuple[Card, ...]) -> RunState:
    """Tell the owned jokers that these playing cards were destroyed, one card at a time
    (Canio gains for each destroyed face card). Callers pass the cards already removed."""
    ctx = _joker_ctx(state, store)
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
        s = joker_state.prevent_death(s, store)  # Mr. Bones: a lost round can be won instead
    if s.phase is Phase.PLAYING and s.round is not None:
        r = s.round
        if r.chips_scored >= r.blind.target_chips:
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
    new_state = apply_fire(new_state, store, result)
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
        boss_triggered=bosses.matador_triggered(state, store, tuple(played), hand.hand_type),
    )
    ctx = replace(
        ctx,
        hand_counts=counts,
        hands_played_run=state.hands_played + 1,
        held=tuple(remaining),
        scoring=tuple(played[i] for i in hand.scoring_indices),
    )
    state, ctx = _rolled(state, ctx)  # this hand's rolls (joker_chance.py)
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
    if hooked:
        gone = tuple(new_state.round.hand[i] for i in hooked)
        new_state = replace(
            new_state,
            round=replace(new_state.round, discard_pile=new_state.round.discard_pile + gone),
        )
        # Hook discards count as discarded cards for jokers (Ramen), in one discard action.
        new_state, hook_ctx = _rolled(new_state, _joker_ctx(new_state, store))
        hook_ctx = replace(hook_ctx, forced_discard=True)
        hook_result = fire(
            new_state.jokers, store, lambda joker: joker.on_discard(hook_ctx, list(gone))
        )
        new_state = apply_fire(new_state, store, hook_result)
    new_state = _draw_into_hand(new_state, hand_now, r.hand_size - len(hand_now), after_play=True)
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


def _draw_into_hand(
    state: RunState, hand: tuple[Card, ...], count: int, *, after_play: bool
) -> RunState:
    """Draw from the round's deck into `hand`. The Serpent draws after a play or a discard; The Fish
    makes the cards drawn after a play face down (`after_play`)."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    count = bosses.draws_after_play(state, count)
    drawn, deck = state.round.deck.draw(max(0, count))
    dealt, state = bosses.deal(state, drawn, first_hand=False, after_play=after_play)
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    return replace(state, round=replace(state.round, deck=deck, hand=hand + dealt))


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
        replace(state, round=new_round), remaining, len(discarded), after_play=False
    )
    new_state = bosses.ensure_forced(new_state)  # Cerulean Bell: new forced card if it was thrown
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
    # Invisible Joker duplicates a joker when it is sold (joker_state.duplicate_on_sell).
    new_state = joker_state.duplicate_on_sell(new_state, store, sold_instance)
    # Diet Cola (a Double Tag) and Luchador (disables the boss). A sold joker has no hooks.
    was_disabled = state.round is not None and state.round.disabled_joker == action.slot
    new_state = joker_mech_c.after_sale(
        new_state, store, sold_instance, was_disabled_slot=was_disabled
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
        and state.round is not None
        and consumables.effect_of(store, choice.item_id) == "tarot.destroy_cards"
    ):
        hanged = tuple(state.round.hand[i] for i in action.targets)
    new_state = packs.pick_pack_item(state, store, action.choice, action.targets)
    if hanged:
        new_state = _fire_destroyed(new_state, store, hanged)
    if choice.kind in ("tarot", "planet", "spectral"):
        kind = choice.kind
        new_state = fire_event(new_state, store, lambda j, c: j.on_consumable_used(c, kind))
    return StepResult(new_state, 0.0, False, {})


def _skip_pack(state: RunState, store: ContentStore, action: SkipPack) -> StepResult:
    new_state = packs.skip_pack(state, store)
    new_state = fire_event(new_state, store, lambda j, c: j.on_pack_skipped(c))
    return StepResult(new_state, 0.0, False, {})


def _use_consumable(state: RunState, store: ContentStore, action: UseConsumable) -> StepResult:
    item = state.consumables[action.slot]
    kind = consumables.kind_of(store, item).value
    # The Hanged Man destroys the targeted hand cards (Canio counts the face cards among them).
    hanged: tuple[Card, ...] = ()
    if state.round is not None and consumables.effect_of(store, item) == "tarot.destroy_cards":
        hanged = tuple(state.round.hand[i] for i in action.targets)
    new_state = consumables.use_from_slot(state, store, action.slot, action.targets)
    if hanged:
        new_state = _fire_destroyed(new_state, store, hanged)
    new_state = fire_event(new_state, store, lambda j, c: j.on_consumable_used(c, kind))
    return StepResult(new_state, 0.0, False, {"used": item})


def _move_joker(state: RunState, store: ContentStore, action: MoveJoker) -> StepResult:
    jokers = _move(state.jokers, action.src, action.dst)
    return StepResult(replace(state, jokers=jokers), 0.0, False, {})


def _move_consumable(state: RunState, store: ContentStore, action: MoveConsumable) -> StepResult:
    consumables = _move(state.consumables, action.src, action.dst)
    bonus = _move(consumable_bonuses(state), action.src, action.dst)
    return StepResult(
        replace(state, consumables=consumables, consumable_sell_bonus=bonus), 0.0, False, {}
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


def _move[T](items: tuple[T, ...], src: int, dst: int) -> tuple[T, ...]:
    """Remove the item at `src`, then insert it at `dst` in the shortened list."""
    kept = list(items)
    item = kept.pop(src)
    kept.insert(dst, item)
    return tuple(kept)
