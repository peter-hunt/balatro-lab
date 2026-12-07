"""The Soul and Black Hole appear in packs at 0.3% per card; other cards do not repeat."""
from __future__ import annotations

from dataclasses import replace

from balatro.content.loader import load_content
from balatro.packs import _roll_choice
from balatro.rng import RngState
from tests.helpers import started_run

STORE = load_content()


def _rate(kind: str, item: str, n: int = 6000) -> float:
    base = started_run(1, STORE)
    hits = 0
    for seed in range(n):
        state = replace(base, rng=RngState.from_seed(seed))
        choice, _ = _roll_choice(state, STORE, kind, set())
        hits += choice.item_id == item
    return hits / n


def test_soul_rate_in_arcana_is_about_point_three_percent() -> None:
    assert 0.0005 < _rate("arcana", "the_soul") < 0.008


def test_black_hole_rate_in_celestial_and_none_in_arcana() -> None:
    assert 0.0005 < _rate("celestial", "black_hole") < 0.008
    assert _rate("arcana", "black_hole", 1500) == 0.0
