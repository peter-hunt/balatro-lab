"""The profile file: lifetime counters and unlocked vouchers, kept between runs (unlocks.py).

Default location ~/.balatro-lab/profile.json; the BALATRO_PROFILE environment variable overrides
it. Replay, sim and tests use no profile, so they stay deterministic. A missing or unreadable file
is a fresh profile.
"""
from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

from balatro import unlocks
from balatro.content.registry import ContentStore
from balatro.state import RunState


def default_path() -> Path:
    env = os.environ.get("BALATRO_PROFILE")
    return Path(env) if env else Path.home() / ".balatro-lab" / "profile.json"


def load(path: Path) -> tuple[dict[str, int], frozenset[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        totals = {str(k): int(v) for k, v in data.get("totals", {}).items()}
        return totals, frozenset(str(v) for v in data.get("unlocked", []))
    except (OSError, ValueError, AttributeError, TypeError):
        return {}, frozenset()


def save(path: Path, state: RunState) -> None:
    """Write the lifetime totals and every voucher unlocked so far."""
    unlocked = state.profile_unlocked | unlocks.unlocked_set(state)
    data = {"totals": unlocks.persistent_totals(state), "unlocked": sorted(unlocked)}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def unlock_all(path: Path | None, state: RunState, store: ContentStore) -> RunState:
    """Mark every upgraded voucher unlocked, in the run and (with a path) in the profile."""
    ids = frozenset(v for v in store.vouchers if store.vouchers[v].tier == "upgraded")
    state = replace(state, profile_unlocked=state.profile_unlocked | ids)
    if path is not None:
        save(path, state)
    return state
