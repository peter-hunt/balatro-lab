"""Batch simulation of seeded runs with the simple policies (`balatro-ml sim`)."""
from __future__ import annotations

import json
from typing import Any

from balatro.content.loader import load_content
from balatro.content.registry import ContentStore
from balatro.rl.policies import POLICY_NAMES
from balatro.rl.runner import SIM_ACTION_CAP
from balatro.rl.runner import simulate as run_simulation


def simulate(
    store: ContentStore,
    seeds: range,
    policy: str,
    max_actions: int = SIM_ACTION_CAP,
    deck: str | None = None,
) -> dict[str, Any]:
    """Play one run per seed with this deck, through the multi-ante stop rule (rl/runner.py).
    Policies are in rl/policies.py: "first", "random" (seeded per run) and "greedy"."""
    return run_simulation(store, seeds, policy, deck, max_actions)


def cmd_sim(seeds: int, start_seed: int, policy: str, as_json: bool, deck: str | None) -> int:
    store = load_content()
    if deck is not None and deck not in store.decks:
        print(f"error: unknown deck {deck!r}. Deck ids are in data/decks.yaml.")
        return 1
    if policy not in POLICY_NAMES:
        print(f"error: unknown policy {policy!r}. Choose from {', '.join(POLICY_NAMES)}.")
        return 1
    stats = simulate(store, range(start_seed, start_seed + seeds), policy, deck=deck)
    if as_json:
        print(json.dumps(stats, indent=2))
    else:
        print(
            f"{stats['runs']} runs ({stats['policy']}, {deck or 'base rules'}): "
            f"{stats['won']} won, "
            f"{stats['lost']} lost, {stats['capped']} capped at {SIM_ACTION_CAP} actions. "
            f"Mean final ante {stats['mean_final_ante']}, max {stats['max_ante']}."
        )
        distribution = ", ".join(f"ante {a}: {n}" for a, n in stats["ante_distribution"].items())
        print(f"Ante reached ({distribution or 'none'}).")
        print("ante  reached  blinds  won  win%   mean score ratio")
        for row in stats["per_ante"]:
            if row["runs_reached"] == 0:
                continue
            print(
                f"{row['ante']:>4}  {row['runs_reached']:>7}  {row['blinds_played']:>6}  "
                f"{row['blinds_won']:>3}  {row['win_rate'] * 100:>4.0f}%  "
                f"{row['mean_score_ratio']:>16}"
            )
    return 0
