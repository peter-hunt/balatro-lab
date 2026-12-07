"""The action codec: a fixed table over the engine's action types."""
from __future__ import annotations

from typing import get_args

import pytest

from balatro.actions import Action, PlayCards, SelectBlind
from balatro.content.loader import load_content
from balatro.engine import legal_actions, new_run
from balatro.rl.codec import (
    ACTION_COUNT,
    ACTIONS,
    decode_action,
    encode_action,
    has_index,
    mask_from_actions,
)
from tests.helpers import started_run

STORE = load_content()


def test_every_engine_action_type_has_indices():
    assert {type(a) for a in ACTIONS} == set(get_args(Action))


def test_each_index_is_a_distinct_action_and_round_trips():
    assert len(set(ACTIONS)) == ACTION_COUNT
    for index in range(ACTION_COUNT):
        assert encode_action(decode_action(index)) == index


def test_play_table_covers_every_1_to_5_card_selection_of_an_8_card_hand():
    plays = [a for a in ACTIONS if isinstance(a, PlayCards)]
    assert len(plays) == 8 + 28 + 56 + 70 + 56  # C(8,1) .. C(8,5)


def test_a_six_card_play_is_outside_the_bounds():
    assert not has_index(PlayCards((0, 1, 2, 3, 4, 5)))
    with pytest.raises(ValueError):
        encode_action(PlayCards((0, 1, 2, 3, 4, 5)))


def test_decode_rejects_out_of_range_indices():
    with pytest.raises(ValueError):
        decode_action(ACTION_COUNT)
    with pytest.raises(ValueError):
        decode_action(-1)


def test_mask_at_blind_select_offers_the_small_blind_choices():
    actions = legal_actions(new_run(0, STORE), STORE)
    mask, unmappable = mask_from_actions(actions)
    assert unmappable == 0
    assert [a for a, ok in zip(ACTIONS, mask, strict=True) if ok] == [
        SelectBlind(skip=False),
        SelectBlind(skip=True),
    ]


def test_every_legal_action_of_a_played_round_has_an_index():
    state = started_run(4, STORE)
    actions = legal_actions(state, STORE)
    _, unmappable = mask_from_actions(actions)
    assert unmappable == 0
    assert all(encode_action(a) < ACTION_COUNT for a in actions)
