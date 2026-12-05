"""Command-line entry point: `python -m balatro` or the `balatro` script.

Two front ends over one core. Neither holds rules; both call the engine.

  Interactive play   petercliengine's CLIEngine (vendored), a REPL with typed command patterns:
                       new [seed] [deck] [stake]   seed random if omitted; deck before stake:
                                              new 42 red white | new 42 - gold | new red white
                                              new 42 stake:black (stake by prefix)
                       legal [all]            legal actions for `do <n>`; `all` adds card combos
                       do <n>                 take legal action number n
                       play 1 3 5 | discard 2 hand positions, counted from 1, up to 5
                       select                 play the upcoming blind
                       skip | skipblind       before a small/big blind: skip it for its tag
                       rerollboss | reroll    before a boss blind: reroll it (Director's Cut/Retcon)
                       buy <slot> | reroll | leave              shop
                       sell [joker] <slot> | sell consumable <slot>   sell a joker or consumable
                       open <slot> | pick <choice> [targets...] | skip     booster packs
                       move joker <src> <dst> | move consumable <src> <dst>
                       use <slot> [targets...]   use a consumable; targets are hand positions
                       state [json]           the run as the game shows it, or as JSON
                       list | ls              same as state
                       joker                  your jokers: name, rarity, edition, stickers, text
                       inspect joker <slot>   one joker in detail: prices, sell price, state, text
                       inspect deck           the whole run's deck by suit, and where each card is
                       deck                   cards still in the deck this blind, by suit
                       score AH KH QH JH 10H  preview a hand: hand type and base chips x mult
                       help / exit
  Batch / testing    argparse subcommands, no REPL:
                       balatro replay <script.txt> [--golden <file>]
                       balatro sim --seeds 1000 [--start-seed 0]
                             [--policy first|random|greedy] [--json]
                       balatro validate-content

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
from balatro.cli.sim import simulate

__all__ = [
    "CommandError",
    "Session",
    "_card_text",
    "build_engine",
    "describe",
    "main",
    "parse_card",
    "render",
    "simulate",
]
