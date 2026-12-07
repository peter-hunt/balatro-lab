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
)
from balatro.cli.render import with_sidebar
from balatro.content.loader import load_content
from balatro.enums import Rank, Suit

STORE = load_content()


@pytest.fixture
def session() -> Session:
    return Session(store=STORE, sort_mode="off")  # the deal order, so positions are predictable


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
    assert "Card plays and discards" in legal[-1]
    full = run(engine, session, "legal all").splitlines()
    assert full[0].split()[0] == "1"
    assert "play 1" in full[0]
    out = run(engine, session, "do 1")
    assert out.splitlines()[0].startswith("✓ Played")
    assert len(session.history) == 2  # select, then the play


def test_commands_need_a_run_first(session):
    assert run(build_engine(), session, "legal") == (
        "Error: No run in progress. Start one with: new <seed>"
    )


def test_play_rejects_bad_positions_without_ending_the_session(session):
    engine = build_engine()
    run(engine, session, "new 42")
    run(engine, session, "select")
    assert run(engine, session, "play 9") == "Error: No card at hand position 9 (the hand has 8)"
    assert run(engine, session, "play 1 1") == "Error: A position was given twice"
    assert session.history == [SelectBlind()]


def test_play_scores_and_advances_the_round(session):
    engine = build_engine()
    run(engine, session, "new 42")
    run(engine, session, "select")
    out = run(engine, session, "play 1 2")
    assert "High Card: base 5 Chips x 1 Mult" in out
    assert out.splitlines()[0].startswith("✓ Played")
    assert "= 14 x 1 = 14 points" in out
    assert session.state.round.chips_scored == 14
    assert session.history == [SelectBlind(), PlayCards((0, 1))]


def test_move_and_use_report_engine_limits(session):
    engine = build_engine()
    run(engine, session, "new 42")
    assert run(engine, session, "use 1") == "Error: No consumable in slot 1 (you hold 0)"
    assert run(engine, session, "use 0") == "Error: Consumable slot numbers count from 1, got 0"
    assert run(engine, session, "move gem 1 2").startswith("Error: Move what?")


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
    assert out.splitlines()[0] == "Straight Flush: 1208 points"


def test_bad_arguments_and_unknown_commands_are_reported(session):
    engine = build_engine()
    assert run(engine, session, "play").startswith("Usage:")
    assert run(engine, session, "nonsense") == (
        "Error: Unknown command 'nonsense'. Type help for the list."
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
    assert "Joker  Common  (Foil, Eternal)" in out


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
    assert "\x1b[38;2;222;77;67m+4 Mult\x1b[0m" in colored


def test_joker_command_without_jokers(session):
    engine = build_engine()
    run(engine, session, "new 42")
    assert run(engine, session, "joker") == "No jokers."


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
        "Error: Legal takes no argument or 'all', got 'bogus'"
    )


def _run(session: Session, text: str) -> str:
    result = with_sidebar(build_engine().run_command(session, text), session.state)
    return "\n".join(render(result))


def test_hands_hides_secret_hands_until_played(session: Session) -> None:
    from dataclasses import replace

    from balatro.enums import HandType

    _run(session, "new 1")
    out = _run(session, "hands")
    assert "Pair" in out and "Flush House" not in out and "???" in out
    assert session.state is not None
    session.state = replace(session.state, played_hands=frozenset({HandType.FLUSH_HOUSE}))
    out = _run(session, "hands")
    assert "Flush House" in out and "Flush Five" not in out


def test_open_pack_blocks_other_actions_and_shows_choices(session: Session) -> None:
    from balatro.actions import OpenPack
    from balatro.engine import legal_actions, step
    from balatro.rl.policies import GreedyPolicy

    _run(session, "new 7")
    assert session.state is not None
    state, policy = session.state, GreedyPolicy()
    for _ in range(200):
        if state.shop is not None:
            break
        action = policy.choose(state, STORE, tuple(legal_actions(state, STORE)))
        state = step(state, STORE, action).state
    assert state.shop is not None
    slot = next(i for i, o in enumerate(state.shop.offers) if o and o.kind == "pack")
    session.state = step(state, STORE, OpenPack(slot)).state
    assert "Picks left" in _run(session, "state")
    assert "pack is open" in _run(session, "leave")
    assert "pack is open" in _run(session, "reroll")
    _run(session, "skip")
    assert session.state.pack is None
    assert "leave" in _run(session, "state")


# --- numbering from 1, feedback and color -----------------------------------------------------


def _to_shop(session: Session):
    """Drive the run to the first shop with the greedy policy and return it."""
    from balatro.engine import legal_actions, step
    from balatro.rl.policies import GreedyPolicy

    _run(session, "new 7")
    state, policy = session.state, GreedyPolicy()
    for _ in range(300):
        if state.shop is not None:
            break
        action = policy.choose(state, STORE, tuple(legal_actions(state, STORE)))
        state = step(state, STORE, action).state
    session.state = state
    return state


def test_every_player_number_counts_from_1_and_zero_is_refused(session: Session) -> None:
    _to_shop(session)
    assert "\n 1  " in "\n" + _run(session, "state")  # shop rows start at 1
    zeros = ("buy 0", "open 0", "sell 0", "sell consumable 0", "use 0", "move joker 0 1", "do 0")
    for command in zeros:
        assert "count from 1" in _run(session, command), command
    before = session.state
    _run(session, "buy 1")
    assert session.state != before  # buy 1 is the first offer


def test_buying_and_leaving_say_what_happened(session: Session) -> None:
    _to_shop(session)
    out = _run(session, "buy 1")
    assert any(word in out for word in ("✓ Bought", "✓ Opened", "✓ Redeemed"))
    assert " for $" in out
    if session.state.pack is None:
        assert "✓ Left the shop." in _run(session, "leave")


def test_picking_from_a_buffoon_pack_reports_the_joker_and_its_slot(session: Session) -> None:
    from balatro.actions import OpenPack
    from balatro.engine import step

    state = _to_shop(session)
    slot = next(i for i, o in enumerate(state.shop.offers) if o and o.kind == "pack")
    session.state = step(state, STORE, OpenPack(slot)).state
    choices = session.state.pack.choices
    pick = next((i for i, c in enumerate(choices, start=1) if c.kind == "joker"), None)
    if pick is None:
        pytest.skip("this seed's first pack has no joker")
    out = _run(session, f"pick {pick}")
    assert "✓ Took" in out and "joker slot 1" in out


def test_suits_use_four_distinct_colors_with_yellow_diamonds_and_blue_clubs():
    from balatro.display import palette

    colors = palette()
    suits = [colors[s] for s in ("hearts", "diamonds", "clubs", "spades")]
    assert len(set(suits)) == 4
    r, g, b = (int(colors["clubs"][i : i + 2], 16) for i in (1, 3, 5))
    assert b > r and b > g  # clubs are blue


def test_a_padded_pill_has_spaces_in_color_and_none_in_plain():
    from balatro.display import style

    assert style("<heading>Shop</heading>", False) == "Shop"
    colored = style("<heading>Shop</heading>", True)
    assert " Shop \x1b[0m" in colored and colored.endswith("\x1b[0m")
