"""Edition and sticker tracking on jokers: the per-copy data and the rules that check it."""
from __future__ import annotations

import pytest

from balatro.content.loader import load_content
from balatro.jokers import check_modifiers, make_joker

STORE = load_content()


def test_a_new_joker_is_base_with_no_stickers():
    joker = make_joker("joker")
    assert joker.edition == "base"
    assert joker.stickers == ()
    assert joker.perish_rounds == 0


def test_make_joker_keeps_edition_and_stickers():
    joker = make_joker("joker", edition="foil", stickers=("eternal",))
    assert joker.edition == "foil"
    assert joker.stickers == ("eternal",)


def test_valid_modifiers_pass_the_check():
    check_modifiers("joker", "polychrome", ("eternal",), STORE)
    check_modifiers("joker", "base", ("rental",), STORE)


@pytest.mark.parametrize(
    ("joker_id", "edition", "stickers", "message"),
    [
        ("joker", "shiny", (), "unknown edition"),
        ("joker", "base", ("gold",), "unknown sticker"),
        ("gros_michel", "base", ("eternal",), "cannot take the eternal sticker"),
        ("joker", "base", ("eternal", "perishable"), "cannot be on the same joker"),
        ("joker", "base", ("rental", "rental"), "given twice"),
    ],
)
def test_invalid_modifiers_are_rejected(joker_id, edition, stickers, message):
    with pytest.raises(ValueError, match=message):
        check_modifiers(joker_id, edition, stickers, STORE)
