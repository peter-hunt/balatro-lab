"""Voucher unlocks: counters, conditions, the shop pool and the profile file."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from balatro import shop
from balatro.actions import PlayCards
from balatro.cli import Session, build_engine, profile_store
from balatro.content.loader import load_content
from balatro.engine import step
from balatro.vouchers import purchase_voucher
from tests.helpers import started_run

STORE = load_content()


def test_locked_upgrade_is_refused_until_condition_met() -> None:
    state = replace(started_run(1, STORE), vouchers=frozenset({"grabber"}))
    with pytest.raises(ValueError, match="locked"):
        purchase_voucher(state, STORE, "nacho_tong")
    state = replace(state, profile_totals={"cards_played": 2500})
    assert "nacho_tong" in purchase_voucher(state, STORE, "nacho_tong").vouchers


def test_profile_unlocked_set_unlocks() -> None:
    state = replace(
        started_run(1, STORE),
        vouchers=frozenset({"seed_money"}),
        profile_unlocked=frozenset({"money_tree"}),
    )
    assert "money_tree" in purchase_voucher(state, STORE, "money_tree").vouchers


def test_playing_cards_counts_toward_totals() -> None:
    state = started_run(1, STORE)
    after = step(state, STORE, PlayCards((0, 1))).state
    assert after.stats["cards_played"] == 2


def test_upgraded_voucher_enters_the_shop_pool_when_ready() -> None:
    state = replace(
        started_run(1, STORE),
        vouchers=frozenset({"overstock"}),
        profile_unlocked=frozenset({"overstock_plus"}),
    )
    seen = set()
    for seed in range(60):
        offer, _ = shop._draw_voucher(replace(state, rng=type(state.rng).from_seed(seed)), STORE)
        seen.add(offer.item_id)
    assert "overstock_plus" in seen
    locked = replace(state, profile_unlocked=frozenset())
    for seed in range(60):
        offer, _ = shop._draw_voucher(replace(locked, rng=type(state.rng).from_seed(seed)), STORE)
        assert offer.item_id != "overstock_plus"


def test_profile_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "p.json"
    session = Session(store=STORE, profile_path=path)
    engine = build_engine()
    engine.run_command(session, "new 5")
    engine.run_command(session, "select")
    engine.run_command(session, "play 1 2")
    assert profile_store.load(path)[0]["cards_played"] == 2
    engine.run_command(session, "new 6")  # the new run starts from the saved totals
    assert session.state is not None and session.state.profile_totals["cards_played"] == 2
    engine.run_command(session, "unlocks all")
    assert "nacho_tong" in profile_store.load(path)[1]
