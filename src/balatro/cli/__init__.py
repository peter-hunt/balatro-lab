"""Command-line entry point: `python -m balatro` or the `balatro` script.

Two front ends over one core. Neither holds rules; both call the engine.

  Interactive play   petercliengine's CLIEngine (vendored, unmodified), wrapped by
                     app.BalatroEngine: short names (p, d, b, s, u...), unique prefixes
                     (disc = discard), a bare number picks from an open pack (and buys in the
                     shop with `quickbuy on`), grouped help, and usage lines. app._SPECS is the
                     command table; the README lists every command.
  Batch / testing    argparse subcommands, no REPL:
                       balatro replay <script.txt> [--golden <file>]
                       balatro validate-content

Every number the player types or reads counts from 1: hand positions, shop slots, pack choices,
joker and consumable slots, and `do <n>`. The engine counts from 0 (see session._index).

Session object (ctx for CLIEngine): holds the current RunState, the ContentStore, the action
history, and the seed. Command handlers return dicts with a "type" key (CLIEngine convention);
`render` turns any result into lines of text, so the REPL, replay and tests share one format.
Colors are explicit <key>...</key> markup (balatro/display.py, palette in data/colors.yaml).
The REPL colors only on a terminal without NO_COLOR; replay and tests always get plain text.
"""
from __future__ import annotations

from balatro.cli.app import build_engine, main
from balatro.cli.commands import _card_text
from balatro.cli.render import render
from balatro.cli.session import CommandError, Session, describe, parse_card

__all__ = [
    "CommandError",
    "Session",
    "_card_text",
    "build_engine",
    "describe",
    "main",
    "parse_card",
    "render",
]
