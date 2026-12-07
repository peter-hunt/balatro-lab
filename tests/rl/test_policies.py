"""Policies: first, random, greedy, and the greedy blind-skip rule."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import shop
from balatro.actions import Discard, LeaveShop, PlayCards, SelectBlind
from balatro.content.loader import load_content
from balatro.engine import legal_actions, new_run, step
from balatro.enums import Phase
from balatro.rl.policies import (
    POLICY_NAMES,
    FirstPolicy,
    GreedyPolicy,
    RandomPolicy,
    estimate_score,
    make_policy,
)
from tests.helpers import cards, started_run

STORE = load_content()


def _with_target(state, target: int):
    """The same round with a different blind target (to force the greedy branch)."""
    assert state.round is not None
    blind = replace(state.round.blind, target_chips=target)
    return replace(state, round=replace(state.round, blind=blind))


def test_make_policy_knows_the_three_names_and_rejects_others():
    assert POLICY_NAMES == ("first", "random", "greedy")
    for name in POLICY_NAMES:
        assert make_policy(name, 0).name == name
    with pytest.raises(ValueError):
        make_policy("best", 0)


def test_first_takes_the_first_non_reorder_action():
    state = started_run(5, STORE)
    actions = legal_actions(state, STORE)
    assert FirstPolicy().choose(state, STORE, actions) == actions[0]


def test_random_policy_is_reproducible_from_its_seed():
    state = started_run(5, STORE)
    actions = legal_actions(state, STORE)
    first = RandomPolicy(7)
    second = RandomPolicy(7)
    picks_a = [first.choose(state, STORE, actions) for _ in range(5)]
    picks_b = [second.choose(state, STORE, actions) for _ in range(5)]
    assert picks_a == picks_b


def test_estimate_prefers_a_pair_to_high_card():
    state = started_run(6, STORE)
    assert estimate_score(state, cards("AS", "AH")) > estimate_score(state, cards("2C", "9D")) > 0


def test_greedy_plays_the_best_estimate_when_the_target_is_easy():
    state = _with_target(started_run(6, STORE), 1)  # any play reaches the per-hand need
    assert state.round is not None
    actions = legal_actions(state, STORE)
    chosen = GreedyPolicy().choose(state, STORE, actions)
    assert isinstance(chosen, PlayCards)
    best = max(
        (a for a in actions if isinstance(a, PlayCards)),
        key=lambda a: estimate_score(state, [state.round.hand[i] for i in a.indices]),
    )
    assert estimate_score(state, [state.round.hand[i] for i in chosen.indices]) == estimate_score(
        state, [state.round.hand[i] for i in best.indices]
    )


def test_greedy_discards_cards_outside_its_best_play_when_the_target_is_out_of_reach():
    state = _with_target(started_run(6, STORE), 10**9)  # no play reaches the need
    assert state.round is not None
    actions = legal_actions(state, STORE)
    chosen = GreedyPolicy().choose(state, STORE, actions)
    assert isinstance(chosen, Discard)
    assert chosen in actions
    assert len(chosen.indices) <= 5


def test_greedy_never_skips_when_skipping_is_off():
    state = new_run(8, STORE)
    policy = GreedyPolicy(skip_blinds=False)
    for _ in range(300):
        if state.phase in (Phase.WON, Phase.LOST):
            break
        action = policy.choose(state, STORE, legal_actions(state, STORE))
        assert not (isinstance(action, SelectBlind) and action.skip)
        state = step(state, STORE, action).state


def test_greedy_leaves_a_shop_it_cannot_pay_for():
    state = new_run(9, STORE)
    shop_state = shop.generate_shop(replace(state, phase=Phase.SHOP, round=None, money=0), STORE)
    action = GreedyPolicy().choose(shop_state, STORE, legal_actions(shop_state, STORE))
    assert action == LeaveShop()
