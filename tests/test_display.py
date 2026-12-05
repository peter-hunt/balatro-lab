"""Display markup: explicit <key>...</key> colors from data/colors.yaml, nothing automatic."""
from __future__ import annotations

from balatro.content.loader import load_content
from balatro.display import markup_problems, palette, style

STORE = load_content()


def test_plain_output_drops_known_tags_and_keeps_other_angle_text():
    assert style("<mult>+4 Mult</mult> and <seed>", False) == "+4 Mult and <seed>"


def test_color_output_uses_truecolor_codes_and_resets():
    out = style("<mult>+4 Mult</mult>", True)
    assert out == "\x1b[38;2;255;76;64m+4 Mult\x1b[0m"


def test_no_auto_coloring_of_untagged_numbers():
    assert style("+4 Mult", True) == "+4 Mult"


def test_every_joker_text_has_valid_markup():
    for joker_id in STORE.jokers:
        joker = STORE.jokers[joker_id]
        assert markup_problems(joker.text) == [], joker_id


def test_every_edition_sticker_and_rarity_used_has_a_color():
    colors = palette()
    for ed_id in STORE.editions:
        ed = STORE.editions[ed_id]
        if ed.id != "base":
            assert ed.id in colors, ed.id
    for joker_id in STORE.jokers:
        joker = STORE.jokers[joker_id]
        assert joker.rarity in colors, joker.rarity


def test_xmult_is_white_text_on_the_wiki_red_pill():
    assert style("<xmult>X2 Mult</xmult>", True) == (
        "\x1b[38;2;255;255;255m\x1b[48;2;255;76;64mX2 Mult\x1b[0m"
    )
    assert style("<xmult>X2 Mult</xmult>", False) == "X2 Mult"
