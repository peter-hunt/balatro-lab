"""Policies. Two kinds, so the sim and the RL environment can share them.

StatePolicy (used by `balatro sim`): sees the RunState, its store and its legal actions, and
returns one Action. Built in: `first` (the first legal non-reorder action), `random` (uniform,
seeded per run) and `greedy` (the heuristic below).

IndexPolicy (the RL hook): sees the observation vector and the action mask (rl/codec.py) and
returns one action index. A learned policy implements this protocol. None is built here: the
only index policy is RandomIndexPolicy, the baseline.

Greedy heuristic (GreedyPolicy). It uses only the engine's public state and hands.evaluate.
It ignores jokers, editions, enhancements and seals when it estimates a hand's score.
  - Blind select: skip the small or big blind when its tag is one that pays out at once or
    helps the next round (WORTH_SKIP_EFFECTS), and only if the tag is applied by the engine
    (tags.IMPLEMENTED_EFFECTS). The tag is peeked with tags.draw_tag, which is pure and gives the
    same tag the skip would give. The boss is never skipped (the legal list already says so).
  - Playing: estimate every legal play as (level chips + chips of the scoring cards) * level mult,
    with a void play (a boss forbids it) scoring 0. Play the best one if it reaches the average
    chips still needed per hand left (target minus chips scored, over hands left). Otherwise
    discard the cards that are not in the best play, up to 5, while discards are left.
    Consumables are never used while playing.
  - Shop: use a consumable that needs no targets (a planet). Buy a joker, or open a pack, when
    the money left after the price is at least SHOP_RESERVE (interest is $1 per $5 held).
    Otherwise leave.
  - Pack: take a choice that needs no targets, else skip.
"""
from __future__ import annotations

import random
from collections.abc import Sequence
from typing import Protocol

from balatro import bosses, shop, tags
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
    SelectBlind,
    SkipPack,
    UseConsumable,
)
from balatro.cards import Card
from balatro.content.registry import ContentStore
from balatro.enums import Phase
from balatro.hands import EvalRules, evaluate
from balatro.preview import preview_points
from balatro.rl.codec import encode_action
from balatro.state import RunState

SHOP_RESERVE = 5  # money kept after a shop purchase (interest is $1 per $5 held)

# Skip tags the greedy policy takes. Only those the engine applies (tags.IMPLEMENTED_EFFECTS).
WORTH_SKIP_EFFECTS = frozenset(
    {
        "tag.economy",  # money now
        "tag.speed",  # money per skip
        "tag.handy",  # money per hand played
        "tag.garbage",  # money per unused discard
        "tag.investment",  # $25 after a boss
        # Juggle (+3 hand size) is left out: a hand of 11 cards is outside the codec's 8 (codec.py).
    }
)


class StatePolicy(Protocol):
    """Picks one of the legal actions. `actions` is legal_actions(state, store), never empty."""

    name: str

    def choose(self, state: RunState, store: ContentStore, actions: tuple[Action, ...]) -> Action:
        ...


class IndexPolicy(Protocol):
    """The RL hook. Takes the observation (rl/encoder.py) and the action mask (rl/codec.py), and
    returns an index whose mask entry is True."""

    def act(self, observation: Sequence[float], mask: Sequence[bool]) -> int:
        ...


class FirstPolicy:
    """The first legal action that is not a reorder; a reorder only if nothing else is."""

    name = "first"

    def choose(self, state: RunState, store: ContentStore, actions: tuple[Action, ...]) -> Action:
        for action in actions:
            if not isinstance(action, (MoveJoker, MoveConsumable)):
                return action
        return actions[0]


class RandomPolicy:
    """Uniform over the legal actions. Its stream is seeded from the run's seed and is separate
    from the game's streams (design.md section 6)."""

    name = "random"

    def __init__(self, seed: int) -> None:
        self._rng = random.Random(seed)

    def choose(self, state: RunState, store: ContentStore, actions: tuple[Action, ...]) -> Action:
        return self._rng.choice(actions)


def estimate_score(state: RunState, played: Sequence[Card]) -> int:
    """A rough score for a play, from the hand level and the scoring cards only (no jokers).
    A play the current boss forbids scores 0, as the engine scores it."""
    hand = evaluate(played, EvalRules())
    if bosses.void_play(state, hand.hand_type, len(played)):
        return 0
    return preview_points(played, hand, state.hand_levels[hand.hand_type])


class GreedyPolicy:
    """The heuristic described in the module docstring. `skip_blinds=False` never skips a blind
    (used to measure what skipping is worth)."""

    name = "greedy"

    def __init__(self, skip_blinds: bool = True) -> None:
        self.skip_blinds = skip_blinds

    def choose(self, state: RunState, store: ContentStore, actions: tuple[Action, ...]) -> Action:
        if state.pack is not None:
            return _pick_from_pack(actions)
        if state.phase is Phase.BLIND_SELECT:
            return self._blind(state, store, actions)
        if state.phase is Phase.PLAYING:
            return self._play(state, actions)
        return self._shop(state, store, actions)

    def _blind(self, state: RunState, store: ContentStore, actions: tuple[Action, ...]) -> Action:
        skip = SelectBlind(skip=True)
        if self.skip_blinds and skip in actions and _worth_skipping(state, store):
            return skip
        return SelectBlind(skip=False)

    def _play(self, state: RunState, actions: tuple[Action, ...]) -> Action:
        r = state.round
        if r is None:
            raise RuntimeError("invariant: r is None")
        plays = [a for a in actions if isinstance(a, PlayCards)]
        discards = [a for a in actions if isinstance(a, Discard)]
        if not plays:
            return discards[0]
        scores = [estimate_score(state, [r.hand[i] for i in a.indices]) for a in plays]
        top = max(range(len(plays)), key=lambda k: scores[k])  # first of the best ties
        best, best_score = plays[top], scores[top]
        needed_per_hand = (r.blind.target_chips - r.chips_scored) / max(r.hands_left, 1)
        if best_score >= needed_per_hand or not discards:
            return best
        keep = set(best.indices)
        drop = tuple(i for i in range(len(r.hand)) if i not in keep)[:5]
        wanted = Discard(drop)
        return wanted if wanted in discards else best

    def _shop(self, state: RunState, store: ContentStore, actions: tuple[Action, ...]) -> Action:
        for action in actions:  # a planet or other item that needs no hand
            if isinstance(action, UseConsumable) and not action.targets:
                return action
        shop_state = state.shop
        if shop_state is not None:
            for action in actions:
                if isinstance(action, (BuyOffer, OpenPack)):
                    offer = shop_state.offers[action.slot]
                    if offer is None:
                        continue
                    wanted = isinstance(action, OpenPack) or offer.kind == "joker"
                    price = shop.offer_price(state, offer)
                    if wanted and state.money - price >= SHOP_RESERVE:
                        return action
        return LeaveShop()


def _pick_from_pack(actions: tuple[Action, ...]) -> Action:
    for action in actions:
        if isinstance(action, PickPackItem) and not action.targets:
            return action
    return SkipPack()


def _worth_skipping(state: RunState, store: ContentStore) -> bool:
    tag_id, _ = tags.draw_tag(state, store)  # pure: the same tag the skip itself would draw
    effect = store.tags[tag_id].effect
    return effect in WORTH_SKIP_EFFECTS and effect in tags.IMPLEMENTED_EFFECTS


class RandomIndexPolicy:
    """The random baseline on the index interface: uniform over the True entries of the mask."""

    def __init__(self, seed: int) -> None:
        self._rng = random.Random(seed)

    def act(self, observation: Sequence[float], mask: Sequence[bool]) -> int:
        legal = [i for i, ok in enumerate(mask) if ok]
        if not legal:
            raise ValueError("no legal action in the mask")
        return self._rng.choice(legal)


class StateIndexPolicy:
    """Adapts a StatePolicy to the index interface. `view` is the environment (see env.py): it
    provides the current state, the store and the legal actions. Used for the greedy baseline."""

    def __init__(self, policy: StatePolicy, view: StateView) -> None:
        self._policy = policy
        self._view = view

    def act(self, observation: Sequence[float], mask: Sequence[bool]) -> int:
        action = self._policy.choose(self._view.state, self._view.store, self._view.legal_actions())
        index = encode_action(action)
        if not mask[index]:
            raise ValueError(f"policy chose a masked action: {action!r}")
        return index


class StateView(Protocol):
    state: RunState
    store: ContentStore

    def legal_actions(self) -> tuple[Action, ...]:
        ...


def make_policy(name: str, seed: int) -> StatePolicy:
    """A fresh StatePolicy by name. `seed` seeds the random policy's stream."""
    if name == "first":
        return FirstPolicy()
    if name == "random":
        return RandomPolicy(seed)
    if name == "greedy":
        return GreedyPolicy()
    raise ValueError(f"unknown policy {name!r}; choose first, random or greedy")


POLICY_NAMES: tuple[str, ...] = ("first", "random", "greedy")
