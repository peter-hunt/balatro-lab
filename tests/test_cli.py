"""The CLI front end: REPL commands, batch replay, and sim. Logic lives in the engine; these
tests check parsing, error handling and output, driving the same CLIEngine the REPL uses."""
from __future__ import annotations

from pathlib import Path

import pytest

from balatro.actions import Discard, PlayCards, SelectBlind
from balatro.cards import Card
from balatro.cli import (
    Session,
    build_engine,
    describe,
    main,
    parse_card,
    render,
    simulate,
)
from balatro.cli.render import with_sidebar
from balatro.content.loader import load_content
from balatro.enums import Rank, Suit

STORE = load_content()


@pytest.fixture
def session() -> Session:
    return Session(store=STORE)


def run(engine, session: Session, text: str) -> str:
    return "\n".join(render(engine.run_command(session, text)))


def test_parse_card_accepts_rank_and_suit_in_any_case():
    assert parse_card("AH") == Card(Rank.ACE, Suit.HEARTS)
    assert parse_card("10s") == Card(Rank.TEN, Suit.SPADES)
    assert parse_card("2c") == Card(Rank.TWO, Suit.CLUBS)


@pytest.mark.parametrize("text", ["", "ZZ", "1H", "AX"])
def test_parse_card_rejects_bad_text(text):
    with pytest.raises(Exception, match="not a card"):
        parse_card(text)


def test_describe_round_trips_play_and_discard():
    assert describe(PlayCards((0, 2, 4))) == "play 1 3 5"
    assert describe(Discard((1,))) == "discard 2"


def test_new_then_legal_and_do_use_the_same_numbering(session):
    engine = build_engine()
    assert "seed 42" in run(engine, session, "new 42")
    run(engine, session, "select")
    legal = run(engine, session, "legal").splitlines()
    assert not any("play" in line for line in legal[:-1])  # card combos are summarized
    assert "card plays and discards" in legal[-1]
    full = run(engine, session, "legal all").splitlines()
    assert full[0].split()[0] == "0"
    assert "play 1" in full[0]
    out = run(engine, session, "do 0")
    assert "play 1" in out.splitlines()[0]
    assert len(session.history) == 2  # select, then the play


def test_commands_need_a_run_first(session):
    assert run(build_engine(), session, "legal") == (
        "error: no run in progress. Start one with: new <seed>"
    )


def test_play_rejects_bad_positions_without_ending_the_session(session):
    engine = build_engine()
    run(engine, session, "new 42")
    run(engine, session, "select")
    assert run(engine, session, "play 9") == "error: no card at hand position 9 (the hand has 8)"
    assert run(engine, session, "play 1 1") == "error: a position was given twice"
    assert session.history == [SelectBlind()]


def test_play_scores_and_advances_the_round(session):
    engine = build_engine()
    run(engine, session, "new 42")
    run(engine, session, "select")
    out = run(engine, session, "play 1 2")
    assert "high_card: base 5 Chips x 1 Mult" in out
    assert "= 14 x 1 = 14 points" in out
    assert session.state.round.chips_scored == 14
    assert session.history == [SelectBlind(), PlayCards((0, 1))]


def test_move_and_use_report_engine_limits(session):
    engine = build_engine()
    run(engine, session, "new 42")
    assert run(engine, session, "use 0") == ("error: not legal now: use 0")
    assert run(engine, session, "move gem 0 1").startswith("error: move what?")


def test_state_json_is_valid_json(session):
    import json

    engine = build_engine()
    run(engine, session, "new 42")
    run(engine, session, "select")
    data = json.loads(run(engine, session, "state json"))
    assert data["ante"] == 1
    assert len(data["round"]["hand"]) == 8


def test_score_standalone_royal_flush_is_straight_flush(session):
    out = run(build_engine(), session, "score AH KH QH JH 10H")
    assert out.splitlines()[0] == "straight_flush: 1208 points"


def test_bad_arguments_and_unknown_commands_are_reported(session):
    engine = build_engine()
    assert run(engine, session, "play").startswith("usage:")
    assert run(engine, session, "nonsense") == (
        "unknown command 'nonsense'. Type 'help' for the list."
    )


def test_exit_produces_no_output(session):
    engine = build_engine()
    assert engine.run_command(session, "exit") == {"type": "exit"}


def test_replay_matches_golden_and_reports_a_diff(tmp_path: Path, capsys):
    script = tmp_path / "script.txt"
    script.write_text("# comment\nnew 42\nplay 1 2\n", encoding="utf-8")
    golden = tmp_path / "golden.txt"

    assert main(["replay", str(script)]) == 0
    golden.write_text(capsys.readouterr().out, encoding="utf-8")

    assert main(["replay", str(script), "--golden", str(golden)]) == 0
    golden.write_text("> new 42\nwrong\n", encoding="utf-8")
    assert main(["replay", str(script), "--golden", str(golden)]) == 1
    assert "-wrong" in capsys.readouterr().out


def test_simulate_is_deterministic_for_a_policy():
    a = simulate(STORE, range(0, 3), "first")
    b = simulate(STORE, range(0, 3), "first")
    assert a == b
    assert a["runs"] == 3
    assert a["won"] + a["lost"] + a["capped"] == 3


def test_validate_content_exits_zero_on_the_shipped_content(capsys):
    assert main(["validate-content"]) == 0
    assert "content ok" in capsys.readouterr().out


def test_list_and_ls_print_the_same_as_state(session):
    engine = build_engine()
    run(engine, session, "new 42")
    state = run(engine, session, "state")
    assert run(engine, session, "list") == state
    assert run(engine, session, "ls") == state


def test_state_shows_the_game_layout_with_jokers_and_modifiers(session):
    import dataclasses

    from balatro.jokers import make_joker

    engine = build_engine()
    run(engine, session, "new 42")
    joker = make_joker("joker", edition="foil", stickers=("eternal",))
    session.state = dataclasses.replace(session.state, jokers=(joker,))
    result = engine.run_command(session, "state")
    out = "\n".join(render(with_sidebar(result, session.state)))  # the sidebar has the ante
    assert "Ante 1/8" in out
    assert "Jokers 1/5" in out
    assert "Joker  common  (Foil, Eternal)" in out


def test_joker_command_lists_text_and_modifiers_in_color(session):
    import dataclasses

    from balatro.cli import render
    from balatro.jokers import make_joker

    engine = build_engine()
    run(engine, session, "new 42")
    joker = make_joker("joker", edition="polychrome", stickers=("perishable",))
    session.state = dataclasses.replace(session.state, jokers=(joker,))
    result = engine.run_command(session, "joker")
    plain = "\n".join(render(result))
    assert "+4 Mult" in plain and "<mult>" not in plain
    assert "Polychrome" in plain and "Perishable 0/5" in plain
    colored = "\n".join(render(result, color=True))
    assert "\x1b[38;2;255;76;64m+4 Mult\x1b[0m" in colored


def test_joker_command_without_jokers(session):
    engine = build_engine()
    run(engine, session, "new 42")
    assert run(engine, session, "joker") == "no jokers"


def test_state_json_reports_joker_modifiers(session):
    import dataclasses
    import json

    from balatro.jokers import make_joker

    engine = build_engine()
    run(engine, session, "new 42")
    joker = make_joker("joker", edition="foil", stickers=("rental",))
    session.state = dataclasses.replace(session.state, jokers=(joker,))
    data = json.loads(run(engine, session, "state json"))
    assert data["jokers"] == [
        {"id": "joker", "edition": "foil", "stickers": ["rental"], "perish_rounds": 0}
    ]


def test_legal_rejects_an_unknown_scope(session):
    engine = build_engine()
    run(engine, session, "new 42")
    assert run(engine, session, "legal bogus") == (
        "error: legal takes no argument or 'all', got 'bogus'"
    )
