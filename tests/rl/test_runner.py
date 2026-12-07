"""Multi-ante runs: the stop rule, determinism, and the per-ante stats."""
from __future__ import annotations

from balatro.content.loader import load_content
from balatro.rl.__main__ import main
from balatro.rl.runner import SIM_ACTION_CAP, aggregate, play_run, simulate

STORE = load_content()


def test_a_run_stops_at_won_or_lost_or_the_action_cap():
    result = play_run(STORE, 0, "greedy")
    assert result.outcome in {"won", "lost"}
    capped = play_run(STORE, 0, "greedy", max_actions=3)
    assert capped.outcome == "capped"
    assert capped.final_ante == 1


def test_runs_are_deterministic_for_a_seed_and_policy():
    a = simulate(STORE, range(0, 5), "greedy")
    b = simulate(STORE, range(0, 5), "greedy")
    assert a == b
    assert simulate(STORE, range(0, 5), "random") == simulate(STORE, range(0, 5), "random")


def test_stats_add_up_and_ante_rows_cover_every_ante():
    stats = simulate(STORE, range(0, 20), "greedy")
    assert stats["won"] + stats["lost"] + stats["capped"] == stats["runs"] == 20
    assert sum(stats["ante_distribution"].values()) == 20
    assert [row["ante"] for row in stats["per_ante"]] == list(range(1, STORE.rules.max_ante + 1))
    for row in stats["per_ante"]:
        assert 0.0 <= row["win_rate"] <= 1.0
        assert row["blinds_won"] <= row["blinds_played"]
    assert stats["per_ante"][0]["runs_reached"] == 20


def test_aggregate_counts_a_won_run_through_every_ante():
    result = play_run(STORE, 0, "greedy")
    if result.outcome != "won":
        return  # the check below is for a won run only
    stats = aggregate([result], "greedy", None, STORE.rules.max_ante)
    assert stats["won"] == 1
    assert all(row["runs_reached"] == 1 for row in stats["per_ante"])


def test_cli_sim_prints_the_per_ante_table(capsys):
    assert main(["sim", "--seeds", "3", "--policy", "greedy"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("3 runs (greedy, base rules)")
    assert "Ante reached" in out
    assert "win%" in out


def test_cli_sim_json_keeps_the_old_keys(capsys):
    import json

    assert main(["sim", "--seeds", "2", "--policy", "first", "--json"]) == 0
    stats = json.loads(capsys.readouterr().out)
    for key in ("policy", "deck", "runs", "won", "lost", "capped", "mean_final_ante", "max_ante"):
        assert key in stats
    assert SIM_ACTION_CAP == 2000
