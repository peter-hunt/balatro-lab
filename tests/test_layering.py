"""The ML side stays apart: nothing outside balatro/rl imports it."""
from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "balatro"
_IMPORT = re.compile(
    r"^\s*(from|import)\s+balatro\.rl\b|^\s*from\s+balatro\s+import\s+.*\brl\b", re.M
)


def test_nothing_outside_rl_imports_rl() -> None:
    offenders = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if "rl" not in p.relative_to(SRC).parts[:1] and _IMPORT.search(p.read_text("utf-8"))
    ]
    assert offenders == []
