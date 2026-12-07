"""`balatro-ml sim`: batch runs are deterministic for a policy."""
from __future__ import annotations

from balatro.content.loader import load_content
from balatro.rl.__main__ import main
from balatro.rl.sim import simulate

STORE = load_content()


def test_simulate_is_deterministic_for_a_policy():
    a = simulate(STORE, range(0, 3), "first")
    b = simulate(STORE, range(0, 3), "first")
    assert a == b
    assert a["runs"] == 3
    assert a["won"] + a["lost"] + a["capped"] == 3


def test_cli_rejects_unknown_deck(capsys):
    assert main(["sim", "--seeds", "1", "--deck", "nope"]) == 1
    assert "unknown deck" in capsys.readouterr().out
