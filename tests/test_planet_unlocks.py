from __future__ import annotations

from dataclasses import replace

from balatro.actions import Discard, PlayCards
from balatro.consumables import planet_unlocked
from balatro.content.loader import load_bundle, load_content, validate
from balatro.engine import step
from balatro.enums import HandType
from tests.helpers import cards, started_run

STORE = load_content()
BUNDLE = load_bundle()


def _with_hand(state, *texts):
    """Replace the dealt hand with known cards, so the played hand type is predictable."""
    return replace(state, round=replace(state.round, hand=tuple(cards(*texts))))


def test_real_planets_gate_eris_ceres_and_planet_x_only():
    gated = {pid: p.requires_played for pid, p in BUNDLE.planets.items() if p.requires_played}
    assert gated == {
        "ceres": "flush_house",
        "eris": "flush_five",
        "planet_x": "five_of_a_kind",
    }


def test_gated_planets_locked_until_their_hand_is_played():
    state = started_run(1, STORE)
    assert not planet_unlocked(state, BUNDLE.planets["eris"])
    assert planet_unlocked(state, BUNDLE.planets["mercury"])
    state = replace(state, played_hands=frozenset({HandType.FLUSH_FIVE}))
    assert planet_unlocked(state, BUNDLE.planets["eris"])
    assert not planet_unlocked(state, BUNDLE.planets["ceres"])


def test_playing_a_hand_records_its_evaluated_type():
    state = _with_hand(started_run(1, STORE), "2S", "2H", "5C", "9D", "KS", "3H", "7C", "JD")
    result = step(state, STORE, PlayCards((0, 1)))
    assert result.info["hand_type"] == "pair"
    assert result.state.played_hands == {HandType.PAIR}


def test_discards_do_not_unlock_anything():
    state = started_run(1, STORE)
    result = step(state, STORE, Discard((0, 1)))
    assert result.state.played_hands == frozenset()


def test_unlock_persists_into_the_next_round():
    state = _with_hand(started_run(1, STORE), "2S", "2H", "5C", "9D", "KS", "3H", "7C", "JD")
    state = step(state, STORE, PlayCards((0, 1))).state
    assert HandType.PAIR in state.played_hands
    # Playing a different hand later keeps the earlier one.
    state = _with_hand(state, "AS", "2D", "3S", "4C", "6H", "8D", "9S", "QC")
    state = step(state, STORE, PlayCards((0,))).state
    assert state.played_hands >= {HandType.PAIR, HandType.HIGH_CARD}


def test_requires_played_must_name_a_real_hand():
    bad = {**BUNDLE.planets, "x": replace(BUNDLE.planets["mercury"], requires_played="nope")}
    report = validate(replace(BUNDLE, planets=bad))
    assert any("requires_played" in e for e in report.errors)
