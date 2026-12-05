from __future__ import annotations

import random
from dataclasses import replace

import pytest

from balatro.actions import Discard, LeaveShop, PlayCards
from balatro.blinds import BlindInfo
from balatro.content.loader import load_content
from balatro.engine import legal_actions, step
from balatro.enums import BlindKind, Phase
from tests.helpers import started_run

STORE = load_content()


def test_new_run_deals_a_full_hand():
    state = started_run(42, STORE)
    assert state.phase is Phase.PLAYING
    assert len(state.round.hand) == 8
    assert len(state.round.deck) == 44
    assert state.round.blind.target_chips == 300


def test_same_seed_same_hand_different_seed_different_hand():
    a = started_run(42, STORE).round.hand
    b = started_run(42, STORE).round.hand
    c = started_run(43, STORE).round.hand
    assert a == b
    assert a != c


def test_action_counts_for_a_full_hand():
    actions = legal_actions(started_run(1, STORE))
    plays = [a for a in actions if isinstance(a, PlayCards)]
    discards = [a for a in actions if isinstance(a, Discard)]
    assert len(plays) == 218  # C(8,1)+...+C(8,5)
    assert len(discards) == 218


def test_illegal_action_is_rejected():
    state = started_run(1, STORE)
    with pytest.raises(ValueError):
        step(state, STORE, PlayCards((0, 1, 2, 3, 4, 5)))  # six cards is never legal


def test_play_keeps_hand_size_and_moves_cards_to_discard():
    state = started_run(7, STORE)
    played_cards = tuple(state.round.hand[i] for i in (0, 1))
    result = step(state, STORE, PlayCards((0, 1)))
    r = result.state.round
    assert len(r.hand) == 8
    assert r.hands_left == 3
    assert r.discard_pile == played_cards
    assert result.info["score"] == r.chips_scored
    assert result.reward == pytest.approx(r.chips_scored / 300)


def test_discard_spends_a_discard_and_redraws():
    state = started_run(7, STORE)
    result = step(state, STORE, Discard((0, 1, 2)))
    r = result.state.round
    assert len(r.hand) == 8
    assert r.discards_left == 2
    assert r.hands_left == 4
    assert len(r.discard_pile) == 3


def test_winning_a_small_blind_goes_to_the_shop():
    state = started_run(7, STORE)
    easy = replace(state.round, blind=BlindInfo(BlindKind.SMALL, 1, target_chips=1))
    state = replace(state, round=easy)
    result = step(state, STORE, PlayCards((0,)))
    assert not result.done
    assert result.state.phase is Phase.SHOP
    assert result.state.round is None
    assert result.state.shop is not None
    assert LeaveShop() in legal_actions(result.state)


def test_losing_when_hands_run_out():
    state = started_run(7, STORE)
    hard = replace(state.round, blind=BlindInfo(BlindKind.SMALL, 1, target_chips=10**9))
    state = replace(state, round=hard)
    done = False
    while not done:
        result = step(state, STORE, PlayCards((0,)))
        state, done = result.state, result.done
    assert state.phase is Phase.LOST
    assert state.round.hands_left == 0


def test_random_policy_always_terminates():
    policy = random.Random(0)  # agent randomness is separate from the game's streams
    for seed in range(20):
        state = started_run(seed, STORE)
        done = False
        steps = 0
        while not done:
            actions = legal_actions(state)
            assert actions, "non-terminal state must have a legal action"
            result = step(state, STORE, policy.choice(actions))
            state, done = result.state, result.done
            steps += 1
            assert steps < 2000
        assert state.phase in (Phase.WON, Phase.LOST)
