"""Front ends: the REPL, replay, validate-content and the argparse entry point."""
from __future__ import annotations

import argparse
import difflib
import inspect
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from balatro.cli import profile_store
from balatro.cli.commands import (
    cmd_buy,
    cmd_consumables,
    cmd_deck,
    cmd_difficulty,
    cmd_discard,
    cmd_do,
    cmd_hands,
    cmd_joker,
    cmd_leave,
    cmd_legal,
    cmd_move,
    cmd_new,
    cmd_open,
    cmd_pick,
    cmd_play,
    cmd_quickbuy,
    cmd_reroll,
    cmd_reroll_boss,
    cmd_score,
    cmd_select,
    cmd_sell,
    cmd_sell_consumable,
    cmd_skip,
    cmd_skip_blind,
    cmd_sort,
    cmd_state,
    cmd_undo,
    cmd_unlocks,
    cmd_use,
    cmd_view,
)
from balatro.cli.render import render, with_sidebar
from balatro.cli.session import Session
from balatro.content.loader import ContentError, load_bundle, load_content, validate
from balatro.content.registry import ContentStore
from balatro.display import style
from balatro.enums import Phase
from balatro.vendor.petercliengine.cliengine import CLIEngine, Command, tokenize

_KINDS = ["joker", "consumable", "j", "c"]


@dataclass(frozen=True)
class Spec:
    """One REPL command: its handler, the patterns the engine matches, the usage shown to the
    player, its help group, and its short names. Hidden commands work but are not listed."""

    name: str
    func: Callable[..., dict[str, Any]]
    patterns: list[str]
    usage: list[str]
    group: str
    aliases: tuple[str, ...] = ()
    hidden: bool = False
    summary: str = ""  # one line for the help list
    values: dict[str, list[str]] = field(default_factory=dict)  # Tab completion by argument
    also: tuple[tuple[str, str], ...] = ()  # more help groups it is listed in: (group, summary)


_TARGETS = "[t1:int] [t2:int] [t3:int] [t4:int] [t5:int]"
_FIVE = "<c1:int> [c2:int] [c3:int] [c4:int] [c5:int]"

_SPECS: list[Spec] = [
    # Run
    Spec("new", cmd_new, ["new <seed:int> [a:str] [b:str]", "new [a:str] [b:str]"],
         ["new [seed] [deck] [stake]"], "Run",
         summary="Start a run: seed, deck, stake (all optional)"),
    Spec("difficulty", cmd_difficulty, ["difficulty"], ["difficulty"], "Run", ("diff",),
         summary="The decks and stakes new can start with"),
    # Lab: tools the game does not have
    Spec("undo", cmd_undo, ["undo"], ["undo"], "Lab",
         summary="Take back the last action"),
    Spec("quickbuy", cmd_quickbuy, ["quickbuy [mode:str]"], ["quickbuy [on|off]"], "Lab",
         summary="In the shop, a number alone buys that slot",
         values={"mode": ["on", "off"]}),
    # Blind select
    Spec("select", cmd_select, ["select"], ["select"], "Blind select", ("sel", "enter"),
         summary="Play the upcoming blind"),
    Spec("skip", cmd_skip, ["skip"], ["skip"], "Blind select",
         summary="Skip the Small or Big Blind for its tag",
         also=(("Pack", "Leave the pack without taking anything"),)),
    # Blind
    Spec("play", cmd_play, [f"play {_FIVE}"], ["play <pos>..."], "Blind", ("p",),
         summary="Play cards by hand position, scored in the order typed"),
    Spec("discard", cmd_discard, [f"discard {_FIVE}"], ["discard <pos>..."], "Blind", ("d",),
         summary="Discard cards by hand position"),
    Spec("use", cmd_use, [f"use <slot:int> {_TARGETS}"], ["use <slot> [pos]..."], "Blind",
         ("u",), summary="Use a consumable, with hand positions if it needs them"),
    Spec("sort", cmd_sort, ["sort [mode:str]"], ["sort [rank|suit|off]"], "Blind",
         summary="Order the hand by rank or suit, or keep the deal order",
         values={"mode": ["rank", "suit", "off"]}),
    Spec("score", cmd_score, ["score <c1:str> [c2:str] [c3:str] [c4:str] [c5:str]"],
         ["score <pos>...", "score <card>...  (e.g. AH KH QH)"], "Blind",
         summary="Preview a hand without playing it"),
    # Shop
    Spec("buy", cmd_buy, ["buy <slot:int>"], ["buy <slot>"], "Shop", ("b",),
         summary="Buy an offer (a pack opens at once)"),
    Spec("sell", cmd_sell, ["sell <kind:str> <slot:int>", "sell <slot:int>"],
         ["sell <slot>", "sell j|c <slot>"], "Shop", ("s",),
         summary="Sell a joker, or a consumable with c", values={"kind": _KINDS}),
    Spec("reroll", cmd_reroll, ["reroll"], ["reroll"], "Shop", ("r",),
         summary="New cards for the random slots",
         also=(("Blind select", "Reroll the boss (with Director's Cut or Retcon)"),)),
    Spec("leave", cmd_leave, ["leave"], ["leave"], "Shop", ("l",),
         summary="Leave the shop for the next blind"),
    Spec("open", cmd_open, ["open <slot:int>"], ["open <slot>"], "Shop",
         summary="Open the pack in a shop slot"),
    Spec("move", cmd_move, ["move <kind:str> <src:int> <dst:int>"], ["move j|c <from> <to>"],
         "Shop", summary="Reorder jokers or consumables", values={"kind": _KINDS}),
    # Pack
    Spec("pick", cmd_pick, [f"pick <choice:int> {_TARGETS}"],
         ["pick <choice> [pos]...", "<choice> [pos]...  (the number alone works)"], "Pack",
         ("pk",), summary="Take a pack choice, with targets if it needs them"),
    # Info
    Spec("state", cmd_state, ["state [fmt:str]"], ["state [json]"], "Info",
         ("st", "list", "ls"), summary="Show the run", values={"fmt": ["json"]}),
    Spec("hands", cmd_hands, ["hands"], ["hands"], "Info", ("h",),
         summary="Poker hand levels and play counts"),
    Spec("joker", cmd_joker, ["joker"], ["joker"], "Info", ("jokers",),
         summary="Your jokers with their modifiers and text"),
    Spec("consumables", cmd_consumables, ["consumables"], ["consumables"], "Info", ("cons",),
         summary="Your consumables with their text and the cards they need"),
    Spec("deck", cmd_deck, ["deck [scope:str]"], ["deck [all]"], "Info",
         summary="Cards left to draw in a blind, else the whole deck (deck all: always)",
         values={"scope": ["all"]}),
    Spec("view", cmd_view, ["view <what:str> <slot:int>", "view <what:str>"],
         ["view j|c|shop|pack|card <n>", "view deck"], "Info", ("v",),
         summary="One joker, consumable, offer, pack choice or card in detail",
         values={"what": ["joker", "consumable", "shop", "pack", "card", "deck"]}),
    Spec("legal", cmd_legal, ["legal [scope:str]"], ["legal [all]"], "Info",
         summary="Legal actions, numbered for do", values={"scope": ["all"]}),
    Spec("do", cmd_do, ["do <n:int>"], ["do <n>"], "Info", summary="Take legal action n"),
    Spec("unlocks", cmd_unlocks, ["unlocks [what:str]"], ["unlocks [all|reset]"], "Info",
         summary="Voucher unlock progress", values={"what": ["all", "reset"]}),
    # Old spellings, kept so existing scripts run. `sell c N`, `skip`, `reroll`, `view` and
    # `difficulty` replace them.
    Spec("inspect", cmd_view, ["inspect <what:str> <slot:int>", "inspect <what:str>"],
         ["inspect j|c|shop|pack|card <n>", "inspect deck"], "Info", ("i",), hidden=True),
    Spec("decks", cmd_difficulty, ["decks"], ["decks"], "Run", hidden=True),
    Spec("stakes", cmd_difficulty, ["stakes"], ["stakes"], "Run", hidden=True),
    Spec("sellconsumable", cmd_sell_consumable, ["sellconsumable <slot:int>"],
         ["sellconsumable <slot>"], "Shop", hidden=True),
    Spec("skipblind", cmd_skip_blind, ["skipblind"], ["skipblind"], "Blind select", hidden=True),
    Spec("rerollboss", cmd_reroll_boss, ["rerollboss"], ["rerollboss"], "Blind select",
         hidden=True),
]
_GROUPS = ("Run", "Blind select", "Blind", "Shop", "Pack", "Info", "Lab")
_BUILTIN_USAGE = {"help": ["help [command]"], "exit": ["exit"], "repeat": ["repeat", "!!"]}


def _label(spec: Spec) -> str:
    """A command and its short names, as the help list shows them: "play (p)"."""
    return spec.name + (f" ({', '.join(spec.aliases)})" if spec.aliases else "")


def _summary(func: Callable[..., Any]) -> str:
    """The first sentence of a handler's docstring."""
    doc = " ".join((func.__doc__ or "").split())
    end = doc.find(". ")
    return doc if end < 0 else doc[: end + 1]


class BalatroEngine(CLIEngine):
    """CLIEngine with the game's conveniences on top: unique command prefixes (`disc 1`), bare
    numbers for an open pack (`2 1 3` is `pick 2 1 3`) or, with quickbuy on, the shop, usage
    lines in place of typed patterns, and grouped help. The vendored engine stays unmodified."""

    def __init__(self, store: ContentStore | None = None) -> None:
        super().__init__()
        self.specs: dict[str, Spec] = {}
        self.last_command: str = ""  # canonical name of the last command run
        for spec in _SPECS:
            completer = self._completer(spec, store)
            self.register(Command(spec.name, spec.func, spec.patterns, aliases=list(spec.aliases),
                                  value_completer=completer))
            self.specs[spec.name] = spec
        help_cmd = Command("help", self._help, ["help [command:str]"], aliases=["?"],
                           value_completer=lambda _a, _t: sorted(self.specs))
        self.commands["help"] = self.commands["?"] = help_cmd

    @staticmethod
    def _completer(
        spec: Spec, store: ContentStore | None
    ) -> Callable[[str, str], list[str]] | None:
        values = dict(spec.values)
        if spec.name == "new" and store is not None:
            words = [d.name.split()[0].lower() for d in store.decks.values()]
            words += [s.id for s in store.stakes.values()]
            words = sorted(set(words))
            values |= {"a": words, "b": words}
        if not values:
            return None
        return lambda arg, _text: values.get(arg, [])

    def _visible(self) -> dict[str, str]:
        """Every visible name and alias, mapped to its command's name."""
        return {
            key: cmd.name
            for key, cmd in self.commands.items()
            if not (cmd.name in self.specs and self.specs[cmd.name].hidden)
        }

    def _help(self, ctx: Any, command: str | None = None) -> dict[str, Any]:
        """Lists the commands by when they are used, or shows one command in detail."""
        if command is None:
            lines: list[str] = []
            groups: dict[str, list[tuple[str, str]]] = {g: [] for g in _GROUPS}
            shown = [spec for spec in self.specs.values() if not spec.hidden]
            for spec in shown:  # a group lists its own commands first, then ones it shares
                groups[spec.group].append((_label(spec), spec.summary or _summary(spec.func)))
            for spec in shown:
                for group, summary in spec.also:
                    groups[group].append((_label(spec), summary))
            groups["Other"] = [
                ("help [command] (?)", "This list, or one command in detail"),
                ("repeat (!!)", "Run the last command again"),
                ("exit", "Leave the game"),
            ]
            for group, rows in groups.items():
                width = max(len(label) for label, _ in rows)
                lines.append(f"<heading>{group}</heading>")
                lines += [
                    f"  <cmd>{label}</cmd>{' ' * (width - len(label))}  <dim>{summary}</dim>"
                    for label, summary in rows
                ]
                lines.append("")
            lines += [
                "<heading>Typing less</heading>",
                "  Any unique start of a command works: <cmd>disc 1</cmd> is <cmd>discard 1</cmd>.",
                "  With a pack open, a number alone picks: <cmd>2 1 3</cmd> is "
                "<cmd>pick 2 1 3</cmd>.",
                "  Card positions count from 1, as shown under the hand.",
            ]
            return {"type": "text", "lines": lines}
        try:
            name = self._resolve(command) or command
        except ValueError as exc:
            return {"type": "error", "message": f"{command!r} could be: {exc}"}
        if name not in self.commands:
            return {"type": "error", "message": f"no such command {command!r}"}
        cmd = self.commands[name]
        found = self.specs.get(cmd.name)
        usage = found.usage if found else _BUILTIN_USAGE.get(cmd.name, [cmd.name])
        lines = ["Usage:", *(f"  <cmd>{u}</cmd>" for u in usage)]
        if found and found.aliases:
            lines.append(f"Short: {', '.join(found.aliases)}")
        if cmd.func.__doc__:
            lines += ["", *inspect.cleandoc(cmd.func.__doc__).splitlines()]
        return {"type": "text", "lines": lines}

    def _resolve(self, word: str) -> str | None:
        """The command a typed word names: itself, an alias, or a unique start of a name.
        Raises ValueError with the candidates when the start is ambiguous."""
        if word in self.commands:
            return word
        names = sorted({name for key, name in self._visible().items() if key.startswith(word)})
        if len(names) > 1:
            raise ValueError(", ".join(names))
        return names[0] if names else None

    def run_command(self, ctx: Any, text: str) -> dict[str, Any]:
        tokens = tokenize(text)
        if not tokens:
            return {"type": "unknown_command", "text": text, "command": ""}
        first = tokens[0]
        if first.isdigit():
            rewritten = self._bare_number(ctx, tokens)
            if isinstance(rewritten, dict):
                return rewritten
            tokens = rewritten
        else:
            try:
                name = self._resolve(first)
            except ValueError as exc:
                return {"type": "error", "message": f"{first!r} could be: {exc}"}
            if name is not None:
                tokens = [name, *tokens[1:]]
        command = self.commands.get(tokens[0])
        self.last_command = command.name if command else ""
        result: dict[str, Any] = super().run_command(ctx, " ".join(_quote(t) for t in tokens))
        if result.get("type") == "bad_arguments" and result.get("command") in self.specs:
            result = {**result, "patterns": self.specs[result["command"]].usage}
        return result

    def _bare_number(self, ctx: Any, tokens: list[str]) -> list[str] | dict[str, Any]:
        state = getattr(ctx, "state", None)
        if state is not None and state.pack is not None:
            return ["pick", *tokens]
        if (
            state is not None
            and state.phase is Phase.SHOP
            and getattr(ctx, "quick_buy", False)
            and len(tokens) == 1
        ):
            return ["buy", *tokens]
        return {
            "type": "error",
            "message": "a number alone picks from an open pack (or buys in the shop with "
            "`quickbuy on`). To play cards: play 1 2 3",
        }


def _quote(token: str) -> str:
    """A token as the vendored tokenizer reads it back (quoted when it has spaces)."""
    return f'"{token}"' if any(c.isspace() for c in token) or not token else token


def build_engine(store: ContentStore | None = None) -> BalatroEngine:
    """The REPL engine with the play commands registered (help, exit and repeat come with it).
    `store` adds Tab completion of deck and stake names to `new`."""
    return BalatroEngine(store)


def wants_sidebar(engine: BalatroEngine, before: Any, session: Session) -> bool:
    """The sidebar follows commands that changed the run, and `state`. Help, errors and
    look-ups print without it."""
    return session.state is not before or engine.last_command == "state"


def run_command(engine: BalatroEngine, session: Session, text: str) -> dict[str, Any]:
    """Run one line and attach the sidebar when it belongs (see wants_sidebar)."""
    before = session.state
    result = engine.run_command(session, text)
    if result.get("type") == "error" or not wants_sidebar(engine, before, session):
        return result
    return with_sidebar(result, session.state)


def _use_color() -> bool:
    """Color only on a terminal, and never when NO_COLOR is set (https://no-color.org)."""
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


def _setup_readline(engine: BalatroEngine) -> None:
    """Tab completion. macOS Python uses libedit, which needs its own binding for Tab."""
    engine.setup_readline(None)
    try:
        import readline
    except ImportError:
        return
    if "libedit" in (readline.__doc__ or ""):
        readline.parse_and_bind("bind ^I rl_complete")


def run_repl(session: Session) -> int:
    engine = build_engine(session.store)
    _setup_readline(engine)
    color = _use_color()
    print(
        style(
            "<heading>Balatro Lab</heading> Type <cmd>new</cmd> to start a run, "
            "<cmd>help</cmd> for commands, <cmd>exit</cmd> to quit. Tab completes.",
            color,
        )
    )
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
        result = run_command(engine, session, text)
        if result.get("type") == "exit":
            return 0
        for line in render(result, color=color):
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
        result = run_command(engine, session, line)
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

    sub.add_parser("validate-content", help="load and check the YAML content")

    args = parser.parse_args(argv)
    if args.command in (None, "repl"):
        return run_repl(Session(store=load_content(), profile_path=profile_store.default_path()))
    if args.command == "replay":
        return cmd_replay(args.script, args.golden)
    return cmd_validate_content()


if __name__ == "__main__":
    raise SystemExit(main())
