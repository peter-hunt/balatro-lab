"""The observation encoder: fixed length, finite, and deterministic."""
from __future__ import annotations

import math

from balatro.content.loader import load_content
from balatro.engine import legal_actions, new_run, step
from balatro.enums import Phase
from balatro.rl.encoder import OBS_SIZE, encode
from balatro.rl.policies import GreedyPolicy
from tests.helpers import started_run

STORE = load_content()


def test_observation_has_the_same_length_in_every_phase():
    state = new_run(1, STORE)
    policy = GreedyPolicy()
    sizes = set()
    for _ in range(400):
        if state.phase in (Phase.WON, Phase.LOST):
            break
        sizes.add(len(encode(state)))
        actions = legal_actions(state, STORE)
        state = step(state, STORE, policy.choose(state, STORE, actions)).state
    assert sizes == {OBS_SIZE}


def test_observation_values_are_finite_and_non_negative():
    values = encode(started_run(2, STORE))
    assert all(math.isfinite(v) and v >= 0.0 for v in values)


def test_observation_is_deterministic_for_a_state():
    state = started_run(3, STORE)
    assert encode(state) == encode(state)
