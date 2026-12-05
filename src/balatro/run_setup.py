"""Starting a run and a round: `new_run`, `start_round`, the per-round random picks.

Split from engine.py. The main loop (`step`, round end, the action handlers) stays in engine.py.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from balatro import (
    blinds,
    bosses,
    decks,
    joker_mech_c,
    tags,
)
from balatro.cards import Deck
from balatro.consumables import (
    planet_unlocked,
)
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, HandType, Phase, Rank, Suit
from balatro.hands import EvalRules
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
