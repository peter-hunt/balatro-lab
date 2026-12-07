"""Terminal styling. Text marks colored spans explicitly as <key>...</key>.

Keys come from data/colors.yaml. A pill value may end in " padded": its text gets a space
inside each end in color output, and none in plain output. There is no automatic coloring: a
span is colored only where the text says so. Nested spans are not supported. With color off
(piped output, NO_COLOR, replay transcripts) the tags are removed and the text is left plain.
"""
from __future__ import annotations

import re
from functools import cache
from importlib.resources import files

import yaml

_TAG = re.compile(r"<(/?)([a-z_]+)>")  # any tag-shaped text; only palette keys are markup
_RESET = "\x1b[0m"


@cache
def palette() -> dict[str, str]:
    """Key -> hex color (for example "#FE5F55"), read from data/colors.yaml."""
    text = files("balatro").joinpath("data/colors.yaml").read_text(encoding="utf-8")
    raw = yaml.safe_load(text)
    return {str(k): str(v) for k, v in raw.items()}


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _padded(value: str) -> bool:
    """A pill value ending in " padded" gets a space inside each end of the pill, in color only."""
    return value.endswith(" padded")


def _sgr(value: str) -> str:
    """ANSI codes for a palette value: "#hex" (text color) or "#text on #background" (a pill)."""
    fg, _, bg = value.removesuffix(" padded").partition(" on ")
    r, g, b = _rgb(fg)
    codes = f"\x1b[38;2;{r};{g};{b}m"
    if bg:
        r, g, b = _rgb(bg)
        codes += f"\x1b[48;2;{r};{g};{b}m"
    return codes


def markup_problems(text: str) -> list[str]:
    """Problems in content text: tag names with no color, and unbalanced open/close tags.
    Used by tests on the YAML text. An empty list means the markup is valid."""
    known = palette()
    problems: list[str] = []
    depth = 0
    for m in _TAG.finditer(text):
        if m.group(2) not in known:
            problems.append(f"unknown color tag {m.group(2)!r}")
        elif m.group(1):
            depth -= 1
        else:
            depth += 1
            if depth > 1:
                problems.append("nested tags are not supported")
    if depth != 0:
        problems.append("unbalanced tags")
    return problems


def style(text: str, color: bool) -> str:
    """Apply the markup. With color=False the known tags are removed; with True they become
    ANSI codes. Tag-shaped text whose name is not a palette key (such as <seed> in help) stays."""
    known = palette()

    def replace(m: re.Match[str]) -> str:
        key = m.group(2)
        if key not in known:
            return m.group(0)
        if not color:
            return ""
        pad = " " if _padded(known[key]) else ""
        return pad + _RESET if m.group(1) else _sgr(known[key]) + pad

    return _TAG.sub(replace, text)
