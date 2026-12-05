"""The vendored petercliengine file must match the copy recorded in src/balatro/vendor/README.md.

Vendored code is changed upstream and re-copied, never edited here. If this fails, the file was
edited in place (revert it), or it was re-copied (update the hash here and in the README)."""
from __future__ import annotations

import hashlib
from pathlib import Path

VENDORED = Path(__file__).resolve().parents[1] / "src/balatro/vendor/petercliengine/cliengine.py"
RECORDED_SHA256 = "cc0f7fb1af6990869394995229bdef4c966d2c93c98f1fec1d06962985140e8d"


def test_vendored_cliengine_is_unmodified() -> None:
    digest = hashlib.sha256(VENDORED.read_bytes()).hexdigest()
    assert digest == RECORDED_SHA256
