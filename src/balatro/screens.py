"""CLI text from template files in balatro/templates/.

Each template is one .txt file named after the template (status.txt, ante_start.txt, ...).
Its lines are the lines printed, top to bottom, so reorder lines in the file to reorder the
screen. A template may be several lines. Tokens are written [name]; the CLI supplies a value for
each one. A value is colored with the palette key of the same name (display.py), so [hands]
prints in the Hands color. A line whose values are all empty is left out, and an empty value
stays empty.

Template files must use only the tokens listed for them in TOKENS below. Tests check this.

A line that starts with # is a comment for whoever edits the file. It is never printed.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from importlib.resources import files

from balatro.display import palette

TOKEN = re.compile(r"\[([a-z_]+\+?)\]")  # a + after a name is part of the token: [reward+]

# The names each template may use.
TOKENS: dict[str, frozenset[str]] = {
    "sidebar": frozenset({"money", "ante", "max_ante", "round", "hands", "discards"}),
    "status": frozenset({"blind_status", "chips", "deck", "discarded"}),
    "blind_status": frozenset({"blind", "target", "reward"}),
    "tags_line": frozenset({"tags"}),
    "ante_start": frozenset({"ante", "small", "big", "boss", "hints"}),
    "blind": frozenset({"name", "state", "target", "reward+", "note", "skip"}),
    "cash_out": frozenset({"name", "count", "held", "times", "total"}),
}


@cache
def template_lines(name: str) -> tuple[str, ...]:
    """The printed lines of templates/<name>.txt, in order. Comment lines (starting with #) are
    dropped. Raises FileNotFoundError if the file is missing."""
    text = files("balatro").joinpath("templates", f"{name}.txt").read_text(encoding="utf-8")
    return tuple(line for line in text.splitlines() if not line.startswith("#"))


def _cash_out_line(key: str) -> str:
    """The text of one row of cash_out.txt, without its key."""
    for line in template_lines("cash_out"):
        name, sep, text = line.partition(": ")
        if sep and name == key:
            return text
    raise KeyError(f"no cash out row {key!r} in templates/cash_out.txt")


def cash_out_order(labels: list[str]) -> list[int]:
    """The order to print cash-out labels in: the order of the rows in cash_out.txt (the header
    and the rental row, which is paid before the cash out, are not ranked). The engine pays in
    its own order (interest is figured before the blind reward); this is display order only.
    A label that matches no row but the last one (a joker's name) goes last. The sort is
    stable, so equal ranks keep the order they were paid in."""
    rows = [
        line.partition(": ")
        for line in template_lines("cash_out")
        if line.partition(": ")[0] not in ("header", "rental")
    ]
    patterns = [
        re.compile("^" + ".*".join(re.escape(part) for part in TOKEN.split(text)[::2]) + "$")
        for _, _, text in rows
    ]

    def rank(label: str) -> int:
        return next((i for i, p in enumerate(patterns) if p.match(label)), len(patterns))

    return sorted(range(len(labels)), key=lambda i: rank(labels[i]))


def cash_out_text(key: str, values: Mapping[str, str] | None = None) -> str:
    """A cash-out label, filled in as plain text (no color), for an entry of the cash out. Labels
    are padded to one width when printed, so they carry no color tags."""
    text = _cash_out_line(key)
    return TOKEN.sub(lambda m: (values or {})[m.group(1)], text)  # a missing value is an error


def cash_out_row(key: str, values: Mapping[str, str] | None = None) -> str:
    """A cash-out row for the printed screen, colored like the other templates (money is green)."""
    return fill_line(_cash_out_line(key), values or {})


def fill_line(line: str, values: Mapping[str, str]) -> str:
    """Replace each [name] with its value, colored when the name is a palette key. An empty
    value stays empty (no color tags around nothing)."""
    known = palette()

    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"no value for [{key}]")
        value = values[key]
        color = key.rstrip("+")  # [reward+] is colored as reward, + included
        if value and color in known:
            return f"<{color}>{value}</{color}>"
        return value

    return TOKEN.sub(sub, line)


def lines(name: str, values: Mapping[str, str]) -> list[str]:
    """A whole template filled in. A line whose tokens all have empty values is left out."""
    out: list[str] = []
    for line in template_lines(name):
        tokens = TOKEN.findall(line)
        if tokens and not any(values.get(t, "") for t in tokens):
            continue
        out.extend(fill_line(line, values).split("\n"))  # a value may span lines (a blind block)
    return out


def template_problems() -> list[str]:
    """Problems with the template files: a missing file, or a token not listed in TOKENS.
    An empty list means the folder is valid."""
    problems: list[str] = []
    folder = files("balatro").joinpath("templates")
    on_disk = {p.name.removesuffix(".txt") for p in folder.iterdir() if p.name.endswith(".txt")}
    for name in sorted(set(TOKENS) | on_disk):
        if name not in on_disk:
            problems.append(f"no template file templates/{name}.txt")
            continue
        if name not in TOKENS:
            problems.append(f"template {name!r} has no TOKENS entry")
            continue
        for line in template_lines(name):
            unknown = set(TOKEN.findall(line)) - TOKENS[name]
            if unknown:
                problems.append(f"{name}: unknown token(s) {sorted(unknown)}")
    return problems
