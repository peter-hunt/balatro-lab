"""ML-side command line: python -m balatro.rl sim [--seeds N] [--policy first|random|greedy]."""
from __future__ import annotations

import argparse

from balatro.rl.policies import POLICY_NAMES
from balatro.rl.sim import cmd_sim


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="balatro-ml", description="Batch runs and ML tooling on top of the Balatro engine."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_sim = sub.add_parser("sim", help="play many seeded runs with a simple policy")
    p_sim.add_argument("--seeds", type=int, default=100)
    p_sim.add_argument("--start-seed", type=int, default=0)
    p_sim.add_argument("--policy", choices=list(POLICY_NAMES), default="first",
                       help="see rl/policies.py")
    p_sim.add_argument("--json", action="store_true")
    p_sim.add_argument("--deck", default=None, help="deck id from data/decks.yaml (default: base)")
    args = parser.parse_args(argv)
    return cmd_sim(args.seeds, args.start_seed, args.policy, args.json, args.deck)


if __name__ == "__main__":
    raise SystemExit(main())
