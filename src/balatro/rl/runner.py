"""Multi-ante runs with a stop rule, and stats per ante (roadmap M8 step 2).

A run starts at ante 1 and goes on until it is lost (WON or LOST phase), or until `max_actions`
actions have been taken (capped). WON means the boss of the final ante was beaten. Each blind
that is played records its ante, kind, whether it was won, and its score ratio (chips scored
over the target, at the end of the blind). Everything is deterministic for a given seed and
policy: the policy's randomness is its own stream (policies.RandomPolicy).
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from balatro.content.registry import ContentStore
from balatro.engine import legal_actions, new_run, step
from balatro.enums import BlindKind, Phase
from balatro.rl.policies import make_policy

SIM_ACTION_CAP = 2000  # a run that has not ended after this many actions is counted as capped
_TERMINAL = (Phase.WON, Phase.LOST)


@dataclass(frozen=True, slots=True)
class BlindResult:
    ante: int
    kind: BlindKind
    won: bool
    score_ratio: float  # chips scored / target when the blind ended


@dataclass(frozen=True, slots=True)
class RunResult:
    seed: int
    outcome: str  # "won", "lost" or "capped"
    final_ante: int  # the ante the run ended in (the max ante when won)
    blinds: tuple[BlindResult, ...]


def play_run(
    store: ContentStore,
    seed: int,
    policy_name: str,
    deck: str | None = None,
    max_actions: int = SIM_ACTION_CAP,
) -> RunResult:
    """Play one run to its stop rule with the named policy."""
    policy = make_policy(policy_name, seed)
    state = new_run(seed, store, deck=deck)
    blinds: list[BlindResult] = []
    for _ in range(max_actions):
        if state.phase in _TERMINAL:
            break
        actions = legal_actions(state, store)
        result = step(state, store, policy.choose(state, store, actions))
        before, after = state, result.state
        round_ended = before.phase is Phase.PLAYING and after.phase is not Phase.PLAYING
        if round_ended and before.round is not None:
            chips = result.info.get("chips_scored", before.round.chips_scored)
            target = before.round.blind.target_chips
            blinds.append(
                BlindResult(
                    ante=before.ante,
                    kind=before.round.blind.kind,
                    won=after.phase is not Phase.LOST,
                    score_ratio=chips / target if target > 0 else 0.0,
                )
            )
        state = after
    outcome = {Phase.WON: "won", Phase.LOST: "lost"}.get(state.phase, "capped")
    return RunResult(seed, outcome, state.ante, tuple(blinds))


def simulate(
    store: ContentStore,
    seeds: Iterable[int],
    policy_name: str,
    deck: str | None = None,
    max_actions: int = SIM_ACTION_CAP,
) -> dict[str, Any]:
    """Play one run per seed and aggregate. The result is JSON-ready."""
    results = [play_run(store, seed, policy_name, deck, max_actions) for seed in seeds]
    return aggregate(results, policy_name, deck, store.rules.max_ante)


def aggregate(
    results: list[RunResult], policy_name: str, deck: str | None, max_ante: int
) -> dict[str, Any]:
    """Counts, the ante distribution and per-ante stats over a list of runs."""
    runs = len(results)
    ante_counts: dict[int, int] = {}
    per_ante = {
        ante: {"ante": ante, "runs_reached": 0, "blinds_played": 0, "blinds_won": 0,
               "ratio_sum": 0.0}
        for ante in range(1, max_ante + 1)
    }
    for result in results:
        ante_counts[result.final_ante] = ante_counts.get(result.final_ante, 0) + 1
        for ante in range(1, min(result.final_ante, max_ante) + 1):
            per_ante[ante]["runs_reached"] += 1
        for blind in result.blinds:
            row = per_ante.setdefault(
                blind.ante,
                {"ante": blind.ante, "runs_reached": 0, "blinds_played": 0, "blinds_won": 0,
                 "ratio_sum": 0.0},
            )
            row["blinds_played"] += 1
            row["blinds_won"] += int(blind.won)
            row["ratio_sum"] += blind.score_ratio
    rows = []
    for ante in sorted(per_ante):
        row = per_ante[ante]
        played = row["blinds_played"]
        rows.append({
            "ante": ante,
            "runs_reached": row["runs_reached"],
            "blinds_played": played,
            "blinds_won": row["blinds_won"],
            "win_rate": round(row["blinds_won"] / played, 3) if played else 0.0,
            "mean_score_ratio": round(row["ratio_sum"] / played, 3) if played else 0.0,
        })
    won = sum(1 for r in results if r.outcome == "won")
    lost = sum(1 for r in results if r.outcome == "lost")
    total_ante = sum(r.final_ante for r in results)
    return {
        "policy": policy_name,
        "deck": deck,
        "runs": runs,
        "won": won,
        "lost": lost,
        "capped": runs - won - lost,
        "mean_final_ante": round(total_ante / runs, 3) if runs else 0.0,
        "max_ante": max((r.final_ante for r in results), default=0),
        "ante_distribution": {str(a): ante_counts[a] for a in sorted(ante_counts)},
        "per_ante": rows,
    }
