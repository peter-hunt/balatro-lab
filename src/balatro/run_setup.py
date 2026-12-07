"""Starting a run and a round: `new_run`, `start_round`, the per-round random picks.

Split from engine.py. The main loop (`step`, round end, the action handlers) stays in engine.py.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from balatro import blinds, bosses, decks, tags, unlocks
from balatro.cards import Deck
from balatro.consumables import (
    planet_unlocked,
)
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, HandType, Phase, Rank, Suit
from balatro.hands import EvalRules
from balatro.joker_classes import special_jokers
from balatro.joker_events import _passive_mods
from balatro.jokers import (
    JokerBase,
)
from balatro.rng import RngState, stream_key
from balatro.scoring import HandLevel
from balatro.state import RoundState, RunRules, RunState
from balatro.vouchers import purchase_voucher

_BLIND_INDEX = {BlindKind.SMALL: 0, BlindKind.BIG: 1, BlindKind.BOSS: 2}


def new_run(
    seed: int,
    store: ContentStore,
    rules: RunRules | None = None,
    deck: str | None = None,
    stake: str = "white",
    profile_totals: dict[str, int] | None = None,
    profile_unlocked: frozenset[str] = frozenset(),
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
        deck_start_size=len(cards),
        hand_levels=initial_hand_levels(store),
        consumables=consumables,
        vouchers=vouchers,
        profile_totals=dict(profile_totals or {}),
        profile_unlocked=profile_unlocked,
    )
    if deck is not None:
        # Starting vouchers are bought, so their rule changes (Crystal Ball, Overstock, ...) apply.
        for voucher_id in store.decks[deck].starting_vouchers:
            state = purchase_voucher(state, store, voucher_id)
    state = blinds.assign_boss(state, store)  # the boss of ante 1, drawn before the first blind
    return unlocks.note_blinds(state)  # the first SelectBlind deals the small blind


BLUE_STAKE_LEVEL = 5  # stakes.yaml: -1 discard per round


def initial_hand_levels(store: ContentStore) -> dict[HandType, HandLevel]:
    """Every hand at level 1, using base values from hands.yaml."""
    levels: dict[HandType, HandLevel] = {}
    for hand_id in store.hands:
        hand = store.hands[hand_id]
        levels[HandType(hand_id)] = HandLevel(level=1, chips=hand.base_chips, mult=hand.base_mult)
    return levels


def _draw_castle_suit(state: RunState, context: dict[str, int]) -> tuple[RunState, Suit | None]:
    """Castle's suit, weighted by the suit composition of the run's deck (wiki: "chosen
    proportionally to the suit composition"). With no suited card in the deck it is None (Castle
    then counts Spades)."""
    suits = list(Suit)
    weights = [
        float(sum(1 for c in state.deck_cards if c.suit is s and not c.is_stone())) for s in suits
    ]
    if sum(weights) == 0:
        return state, None
    index, rng = state.rng.draw_weighted(stream_key("castle_suit", **context), weights)
    return replace(state, rng=rng), suits[index]


def _draw_mail_rank(state: RunState, context: dict[str, int]) -> tuple[RunState, Rank]:
    """Mail-In Rebate's rank, weighted by the run's deck (Ace when the deck has none)."""
    ranks = list(Rank)
    weights = [
        float(sum(1 for c in state.deck_cards if c.rank is r and not c.is_stone())) for r in ranks
    ]
    if sum(weights) == 0:
        return state, Rank.ACE
    index, rng = state.rng.draw_weighted(stream_key("mail_rank", **context), weights)
    return replace(state, rng=rng), ranks[index]


def _draw_todo_hand(
    state: RunState, store: ContentStore, context: dict[str, int]
) -> tuple[RunState, HandType]:
    """To Do List's poker hand, uniform over the hands a Planet card could show now (a secret hand
    counts once it has been played; planet_unlocked is the same gate). The hand it already has
    is left out, so each change is to a different hand (the game redraws until it differs)."""
    hands = [
        HandType(store.planets[pid].hand)
        for pid in store.planets
        if planet_unlocked(state, store.planets[pid])
    ]
    if len(hands) > 1 and state.todo_hand in hands:
        hands.remove(state.todo_hand)
    index, rng = state.rng.draw_index(stream_key("to_do_list", **context), len(hands))
    return replace(state, rng=rng), hands[index]


def refresh_round_choices(
    state: RunState, store: ContentStore, *, ante: int, blind: int, redraw: bool
) -> RunState:
    """The per-round picks of To Do List (a poker hand), Mail-In Rebate (a rank) and Castle (a
    suit). They are kept on the run, not the round: the game changes them at the end of a round,
    so the shop already shows the new one. `redraw` picks again (round end); otherwise only a
    joker that has no pick yet gets one (it was just bought, or the run just began). A pick is
    drawn only while its joker is owned, from its own stream, so other runs draw nothing extra
    (mechanism Q17), and it is forgotten when the joker is gone."""
    owned = {joker.id for joker in state.jokers}
    context = {"ante": ante, "blind": blind, "end": int(redraw)}
    if "to_do_list" not in owned:
        state = replace(state, todo_hand=None)
    elif redraw or state.todo_hand is None:
        state, hand = _draw_todo_hand(state, store, context)
        state = replace(state, todo_hand=hand)
    if "mail_in_rebate" not in owned:
        state = replace(state, mail_rank=None)
    elif redraw or state.mail_rank is None:
        state, rank = _draw_mail_rank(state, context)
        state = replace(state, mail_rank=rank)
    if "castle" not in owned:
        state = replace(state, castle_suit=None)
    elif redraw or state.castle_suit is None:
        state, suit = _draw_castle_suit(state, context)
        state = replace(state, castle_suit=suit)
    return state


def start_round(state: RunState, store: ContentStore, kind: BlindKind) -> RunState:
    """Shuffle the deck with this round's stream and deal a full hand."""
    boss_id = state.ante_boss if kind is BlindKind.BOSS else None
    # Chicot: every Boss Blind's effect is off, so the requirement and the boss rules are the
    # standard ones (special_jokers.standard_boss_target). The blind keeps its id for the reward.
    boss_off = boss_id is not None and _passive_mods(state, store).bosses_disabled
    if boss_off and boss_id is not None:
        target = int(
            special_jokers.standard_boss_target(store, state.ante, state.stake, boss_id)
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
    state = refresh_round_choices(
        state, store, ante=state.ante, blind=_BLIND_INDEX[kind], redraw=False
    )
    round_state = RoundState(
        blind=blind,
        deck=deck,
        hand=hand,
        discard_pile=(),
        hands_left=state.rules.hands_per_round + passive.hands,
        discards_left=state.rules.discards_per_round + passive.discards,
        chips_scored=0,
        hand_size=hand_size,
        round_rank=state.mail_rank,
        round_hand=state.todo_hand,
        round_suit=state.castle_suit,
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
    dealt, state = bosses.deal(
        state,
        state.round.hand,
        first_hand=True,
        after_play=False,
        odds_doubled=_passive_mods(state, store).odds_doubled,
    )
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
