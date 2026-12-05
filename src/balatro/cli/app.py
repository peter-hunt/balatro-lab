"""Front ends: the REPL, replay, validate-content and the argparse entry point."""
from __future__ import annotations

import argparse
import difflib
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from balatro.cli.commands import (
    cmd_buy,
    cmd_deck,
    cmd_decks,
    cmd_discard,
    cmd_do,
    cmd_inspect,
    cmd_joker,
    cmd_leave,
    cmd_legal,
    cmd_move,
    cmd_new,
    cmd_open,
    cmd_pick,
    cmd_play,
    cmd_reroll,
    cmd_reroll_boss,
    cmd_score,
    cmd_select,
    cmd_sell,
    cmd_sell_consumable,
    cmd_skip,
    cmd_skip_blind,
    cmd_stakes,
    cmd_state,
    cmd_use,
)
from balatro.cli.render import render, with_sidebar
from balatro.cli.session import Session
from balatro.cli.sim import cmd_sim
from balatro.content.loader import ContentError, load_bundle, load_content, validate
from balatro.vendor.petercliengine.cliengine import CLIEngine, Command

_COMMANDS: list[tuple[str, Callable[..., dict[str, Any]], list[str]]] = [
    ("new", cmd_new, ["new <seed:int> [a:str] [b:str]", "new [a:str] [b:str]"]),
    ("decks", cmd_decks, ["decks"]),
    ("stakes", cmd_stakes, ["stakes"]),
    ("legal", cmd_legal, ["legal [scope:str]"]),
    ("do", cmd_do, ["do <n:int>"]),
    ("play", cmd_play, ["play <c1:int> [c2:int] [c3:int] [c4:int] [c5:int]"]),
    ("discard", cmd_discard, ["discard <c1:int> [c2:int] [c3:int] [c4:int] [c5:int]"]),
    ("select", cmd_select, ["select"]),
    ("buy", cmd_buy, ["buy <slot:int>"]),
    ("sell", cmd_sell, ["sell <kind:str> <slot:int>", "sell <slot:int>"]),
    ("sellconsumable", cmd_sell_consumable, ["sellconsumable <slot:int>"]),
    ("reroll", cmd_reroll, ["reroll"]),
    ("skipblind", cmd_skip_blind, ["skipblind"]),
    ("rerollboss", cmd_reroll_boss, ["rerollboss"]),
    ("leave", cmd_leave, ["leave"]),
    ("open", cmd_open, ["open <slot:int>"]),
    ("pick", cmd_pick, ["pick <choice:int> [t1:int] [t2:int] [t3:int] [t4:int] [t5:int]"]),
    ("skip", cmd_skip, ["skip"]),
    ("use", cmd_use, ["use <slot:int> [t1:int] [t2:int] [t3:int] [t4:int] [t5:int]"]),
    ("move", cmd_move, ["move <kind:str> <src:int> <dst:int>"]),
    ("state", cmd_state, ["state [fmt:str]"]),
    ("list", cmd_state, ["list"]),
    ("ls", cmd_state, ["ls"]),
    ("joker", cmd_joker, ["joker"]),
    ("deck", cmd_deck, ["deck"]),
    ("inspect", cmd_inspect, ["inspect <what:str> <slot:int>", "inspect <what:str>"]),
    ("score", cmd_score, ["score <c1:str> [c2:str] [c3:str] [c4:str] [c5:str]"]),
]


def build_engine() -> CLIEngine:
    """A CLIEngine with the play commands registered (help, exit and repeat come with it)."""
    engine = CLIEngine()
    for name, func, patterns in _COMMANDS:
        engine.register(Command(name, func, patterns))
    return engine


def _use_color() -> bool:
    """Color only on a terminal, and never when NO_COLOR is set (https://no-color.org)."""
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


def run_repl(session: Session) -> int:
    engine = build_engine()
    print("balatro: type 'new <seed>' to start a run, 'help' for commands, 'exit' to quit.")
    while True:
        try:
            text = engine.read_command("balatro> ")
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print()
            continue
        if not text:
            continue
        result = with_sidebar(engine.run_command(session, text), session.state)
        if result.get("type") == "exit":
            return 0
        for line in render(result, color=_use_color()):
            print(line)


def cmd_replay(script: Path, golden: Path | None) -> int:
    """Run the commands in `script` (blank lines and # comments skipped) and print a transcript.

    With --golden, compare the transcript to that file and print a diff on mismatch (exit 1).
    """
    engine = build_engine()
    session = Session(store=load_content())
    out: list[str] = []
    for raw in script.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        out.append(f"> {line}")
        result = with_sidebar(engine.run_command(session, line), session.state)
        if result.get("type") == "exit":
            break
        out.extend(render(result))
    transcript = "\n".join(out) + "\n"

    if golden is None:
        sys.stdout.write(transcript)
        return 0
    expected = golden.read_text(encoding="utf-8")
    if expected == transcript:
        print(f"replay matches {golden}")
        return 0
    sys.stdout.writelines(
        difflib.unified_diff(
            expected.splitlines(keepends=True),
            transcript.splitlines(keepends=True),
            fromfile=str(golden),
            tofile=str(script),
        )
    )
    return 1


def cmd_validate_content() -> int:
    try:
        bundle = load_bundle()
    except ContentError as exc:
        print(f"error: {exc}")
        return 1
    report = validate(bundle)
    for warning in report.warnings:
        print(f"warning: {warning}")
    for error in report.errors:
        print(f"error: {error}")
    if report.ok:
        print(f"content ok ({len(report.warnings)} warnings)")
        return 0
    return 1


def main(argv: list[str] | None = None) -> int:
    """Dispatch to the REPL (no subcommand) or a batch subcommand. Returns a process exit code."""
    parser = argparse.ArgumentParser(prog="balatro", description="Balatro simulator CLI.")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("repl", help="interactive play (the default)")

    p_replay = sub.add_parser("replay", help="run a script of commands")
    p_replay.add_argument("script", type=Path)
    p_replay.add_argument("--golden", type=Path, help="expected transcript to compare with")

    p_sim = sub.add_parser("sim", help="play many seeded runs with a simple policy")
    p_sim.add_argument("--seeds", type=int, default=100)
    p_sim.add_argument("--start-seed", type=int, default=0)
    p_sim.add_argument("--policy", choices=["first", "random", "greedy"], default="first",
                       help="first, random, or greedy (see rl/policies.py)")
    p_sim.add_argument("--json", action="store_true")
    p_sim.add_argument("--deck", default=None, help="deck id from data/decks.yaml (default: base)")

    sub.add_parser("validate-content", help="load and check the YAML content")

    args = parser.parse_args(argv)
    if args.command in (None, "repl"):
        return run_repl(Session(store=load_content()))
    if args.command == "replay":
        return cmd_replay(args.script, args.golden)
    if args.command == "sim":
        return cmd_sim(args.seeds, args.start_seed, args.policy, args.json, args.deck)
    return cmd_validate_content()


if __name__ == "__main__":
    raise SystemExit(main())
