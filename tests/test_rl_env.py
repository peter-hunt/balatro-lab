"""The RL environment: reset, step, the mask, and the optional gymnasium base."""
from __future__ import annotations

import importlib.util

import pytest

from balatro.actions import SelectBlind
from balatro.content.loader import load_content
from balatro.enums import Phase
from balatro.rl.codec import ACTION_COUNT, encode_action
from balatro.rl.encoder import OBS_SIZE
from balatro.rl.env import BalatroEnv

STORE = load_content()


def test_reset_returns_an_observation_and_a_mask_with_legal_entries():
    env = BalatroEnv(store=STORE)
    obs, info = env.reset(seed=3)
    assert len(obs) == OBS_SIZE
    assert info["phase"] == Phase.BLIND_SELECT.value
    mask = env.action_mask()
    assert len(mask) == ACTION_COUNT
    assert sum(mask) == 2  # SelectBlind, and the skip (a small blind)


def test_stepping_a_masked_index_is_an_error():
    env = BalatroEnv(store=STORE)
    env.reset(seed=3)
    masked = env.action_mask().index(False)
    with pytest.raises(ValueError):
        env.step(masked)


def test_a_run_with_legal_steps_ends_at_won_or_lost_and_is_reproducible():
    def play(seed: int) -> list[float]:
        env = BalatroEnv(store=STORE)
        env.reset(seed=seed)
        reward_sum = 0.0
        for _ in range(3000):
            index = next(i for i, ok in enumerate(env.action_mask()) if ok)  # first legal
            _, reward, terminated, truncated, _ = env.step(index)
            reward_sum += reward
            if terminated or truncated:
                break
        assert terminated or truncated
        return [reward_sum]

    assert play(11) == play(11)


def test_truncates_at_max_actions():
    env = BalatroEnv(store=STORE, max_actions=2)
    env.reset(seed=4)
    _, _, _, truncated, _ = env.step(encode_action(SelectBlind(skip=False)))
    assert not truncated
    index = next(i for i, ok in enumerate(env.action_mask()) if ok)
    _, _, terminated, truncated, _ = env.step(index)
    assert truncated or terminated


def test_gymnasium_base_only_when_importable():
    from balatro.rl import env as env_module

    available = importlib.util.find_spec("gymnasium") is not None
    assert env_module._HAVE_GYMNASIUM is available
