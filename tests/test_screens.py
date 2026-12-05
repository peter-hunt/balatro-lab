"""CLI text templates (balatro/templates/*.txt): tokens, coloring, empty lines, blind blocks."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import screens
from balatro.actions import SellConsumable
from balatro.cards import Card
from balatro.cli import Session, _card_text, build_engine, render
from balatro.cli.render import sidebar_lines, with_sidebar
from balatro.content.loader import load_content
from balatro.display import style
from balatro.engine import legal_actions, step
from balatro.enums import BlindKind, Phase, Rank, Suit
from tests.helpers import started_run

STORE = load_content()


def _side(state) -> str:
    """The sidebar as plain text."""
    return "\n".join(style(line, False) for line in sidebar_lines(state))


def _session(*commands: str) -> tuple[Session, list[str]]:
    session = Session(store=STORE)
    engine = build_engine()
    out: list[str] = []
    for command in commands:
        out = render(engine.run_command(session, command))
    return session, out


def test_templates_use_only_their_listed_tokens():
    assert screens.template_problems() == []


def test_a_token_is_colored_with_the_palette_key_of_its_name():
    assert screens.fill_line("Hands [hands]", {"hands": "3"}) == "Hands <hands>3</hands>"
    assert screens.fill_line("[target]", {"target": "800"}) == "800"  # not a palette key


def test_a_plus_token_is_colored_as_its_base_name_with_the_plus_inside():
    assert screens.fill_line("[reward+]", {"reward+": "$$$+"}) == "<reward>$$$+</reward>"


def test_an_empty_value_stays_empty_with_no_color_tags():
    assert screens.fill_line("[money]", {"money": ""}) == ""


def test_an_unsupplied_token_is_an_error():
    with pytest.raises(KeyError, match="nope"):
        screens.fill_line("[nope]", {})


def test_a_line_whose_values_are_all_empty_is_left_out():
    values = {"ante": "2", "small": "", "big": "", "boss": "The Psychic row", "skip": ""}
    out = [style(line, False) for line in screens.lines("ante_start", values)]
    assert out == ["Blinds in Ante 2", "", "The Psychic row", "Enter the blind with: select"]


def test_a_value_spanning_lines_becomes_several_lines():
    values = {"ante": "2", "small": "a\nb", "big": "", "boss": "", "skip": ""}
    out = [style(line, False) for line in screens.lines("ante_start", values)]
    assert out[2:4] == ["a", "b"]


def test_a_new_run_lists_each_blind_with_its_state_and_reward():
    _, out = _session("new 42")
    assert "Blinds in Ante 1" in out
    i = out.index("Blinds in Ante 1")
    assert out[i + 2 : i + 6] == [
        "Small Blind (Select)",
        "Score at least 300",
        "Reward: $$$+",
        "or D6 Tag Skip Blind",
    ]
    assert out[i + 7 : i + 10] == ["Big Blind (Upcoming)", "Score at least 450", "Reward: $$$$+"]
    assert out[i + 11 : i + 15] == [
        "The Psychic (Upcoming)",
        "Score at least 600",
        "Reward: $$$$$+",
        "Must play 5 cards.",  # the boss's note
    ]
    assert "Enter the blind with: select" in out
    assert "Skip it for its tag with: skip" in out


def test_only_a_boss_blind_has_a_note():
    _, out = _session("new 42")
    small = out.index("Small Blind (Select)")
    boss = out.index("The Psychic (Upcoming)")
    assert "Must play 5 cards." not in out[small:boss]
    assert "Must play 5 cards." in out[boss:]


def test_blind_select_shows_no_blind_status_or_separator_above_the_table():
    session, out = _session("new 42")
    assert "---" not in out  # the separators belong to a blind being played
    assert "Small Blind" not in out[: out.index("Blinds in Ante 1")]
    side = _side(session.state)
    assert "Ante 1/8" in side and "Round 1" in side
    assert "Hands" not in side and "Discards" not in side  # hidden at blind select


def _skip_line_tag(out: list[str]) -> str:
    line = next(s for s in out if s.startswith("or ") and s.endswith(" Skip Blind"))
    return line.removeprefix("or ").removesuffix(" Skip Blind")


def test_the_skip_line_names_the_tag_that_the_skip_gives():
    session, out = _session("new 42")
    small_tag = _skip_line_tag(out)
    engine = build_engine()
    skipped = render(engine.run_command(session, "skip"))
    assert f"skipped the Small Blind: gained {small_tag}." in skipped
    # Once the Small Blind is skipped, the Big Blind is Select and previews its own tag.
    big_out = render(engine.run_command(session, "state"))
    big_tag = _skip_line_tag(big_out)
    skipped = render(engine.run_command(session, "skip"))
    assert f"skipped the Big Blind: gained {big_tag}." in skipped


def test_the_boss_select_offers_up_the_ante_and_refresh_not_a_skip():
    session, _ = _session("new 42")
    session.state = replace(session.state, next_blind=BlindKind.BOSS)
    out = render(build_engine().run_command(session, "state"))
    assert "The Psychic (Select)" in out
    assert "Up the Ante" in out
    assert "Raise all Blinds" in out
    assert "Refresh Blinds" in out
    assert not any(line.endswith(" Skip Blind") for line in out)


def test_the_plus_on_the_reward_is_gold_with_the_dollars():
    colored = "\n".join(
        render(
            Session(store=STORE) and build_engine().run_command(Session(store=STORE), "new 42"),
            color=True,
        )
    )
    assert "Reward: \x1b[38;2;245;178;68m$$$+\x1b[0m" in colored


def test_the_ante_number_is_gold_and_the_last_ante_is_white():
    session = Session(store=STORE)
    result = build_engine().run_command(session, "new 42")
    colored = "\n".join(render(with_sidebar(result, session.state), color=True))
    gold = "\x1b[38;2;245;178;68m"
    white = "\x1b[38;2;255;255;255m"
    assert f"Ante {gold}1\x1b[0m/{white}8\x1b[0m" in colored


def test_a_skipped_blind_is_defeated_and_the_next_one_is_select():
    _, out = _session("new 42", "skip", "state")
    assert "Small Blind (Defeated)" in out
    assert "Big Blind (Select)" in out
    assert "Score at least 300" not in out  # a Defeated blind shows only its name
    assert "The Psychic (Upcoming)" in out


def test_leaving_the_shop_into_a_new_ante_lists_its_blinds():
    session, _ = _session("new 42", "select")
    state = session.state
    assert state is not None
    boss_round = replace(
        state.round,
        blind=replace(state.round.blind, kind=BlindKind.BOSS, boss_id=state.ante_boss),
    )
    boss_round = replace(boss_round, chips_scored=boss_round.blind.target_chips - 1)
    session.state = replace(state, round=boss_round)
    engine = build_engine()
    engine.run_command(session, "play 1 2 3 4 5")  # five cards: legal under every boss
    out = "\n".join(render(engine.run_command(session, "leave")))
    assert "ante 2  phase blind_select" in out
    assert "Blinds in Ante 2" in out
    assert "Score at least 800" in out  # Ante 2 white base 800, small blind x1


def test_entering_a_blind_shows_its_target_and_the_drawn_hand_without_state():
    _, out = _session("new 42", "select")
    assert "Score at least 300" in out
    assert "Round score 0" in out
    assert any(line.startswith("Hand:  ") for line in out)


def test_in_a_blind_the_status_shows_score_target_and_reward_without_a_plus():
    _, out = _session("new 42", "select", "state")
    assert "Score at least 300" in out
    assert "Reward: $$$" in out
    assert "Round score 0" in out
    assert "Reward: $$$+" not in out


def test_the_sidebar_shows_hands_and_discards_once_a_blind_is_played():
    session, _ = _session("new 42", "select")
    side = _side(session.state)
    assert "Hands 4" in side and "Discards 3" in side
    assert "Money $4" in side and "Ante 1/8" in side and "Round 1" in side


def test_the_round_number_goes_up_when_a_blind_is_entered():
    session, _ = _session("new 42")
    side = _side(session.state)
    assert "Ante 1/8" in side and "Round 1" in side  # before entering: the next blind's number
    engine = build_engine()
    engine.run_command(session, "select")
    assert session.state.round_number == 1
    state = session.state
    session.state = replace(
        state, round=replace(state.round, chips_scored=state.round.blind.target_chips - 1)
    )
    engine.run_command(session, "play 1")
    engine.run_command(session, "leave")
    engine.run_command(session, "select")
    assert session.state.round_number == 2


def test_skipping_a_blind_does_not_count_as_entering_one():
    session, _ = _session("new 42", "skip")
    assert session.state.round_number == 0


def test_comment_lines_in_template_files_are_never_printed():
    for name in screens.TOKENS:
        assert all(not line.startswith("#") for line in screens.template_lines(name)), name
    values = {"ante": "1", "max_ante": "8", "round": "1", "blind": "x", "money": "$1"}
    assert "Tokens:" not in "\n".join(screens.lines("status", values))


def test_card_text_lists_enhancement_edition_and_seal():
    card = Card(Rank.ACE, Suit.SPADES, enhancement="gold")
    assert _card_text(card, STORE) == f"A[{STORE.enhancements['gold'].name}]"
    assert _card_text(Card(Rank.TEN, Suit.HEARTS), STORE) == "10"


def test_selling_a_consumable_in_the_shop_pays_half_its_price():
    state = replace(started_run(1, STORE), phase=Phase.SHOP, round=None, consumables=("the_fool",))
    assert SellConsumable(0) in legal_actions(state)
    result = step(state, STORE, SellConsumable(0))
    assert result.state.consumables == ()
    assert result.state.money == state.money + STORE.shop.tarot_cost // 2
