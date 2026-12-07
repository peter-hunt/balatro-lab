"""`new <seed> [deck] [stake]`: names in any order, prefixes, and stake-gated sticker sets."""
from __future__ import annotations

import pytest

from balatro import modifiers
from balatro.cli import Session, build_engine, render
from balatro.content.loader import load_content
from tests.helpers import started_run

STORE = load_content()


def _run(line):
    session = Session(store=STORE)
    engine = build_engine()
    out = "\n".join(render(engine.run_command(session, line)))
    return session, out


@pytest.mark.parametrize(
    "line, deck, stake",
    [
        ("new 42", None, "white"),
        ("new 42 -", None, "white"),
        ("new 42 red white", "red", "white"),
        ("new 42 blue black", "blue", "black"),
        ("new 42 black", "black", "white"),  # a bare black is the deck: the deck comes first
        ("new 42 - black", None, "black"),
        ("new 42 stake:black", None, "black"),
        ("new 42 deck:black stake:gold", "black", "gold"),
        ("new 42 RED gold", "red", "gold"),  # case-insensitive
    ],
)
def test_deck_and_stake_words_in_any_order(line, deck, stake):
    session, _ = _run(line)
    assert session.state.deck_id == deck
    assert session.state.stake == stake


def test_the_confirmation_names_the_deck_and_stake():
    _, out = _run("new 42 red white")
    assert out.splitlines()[0] == "✓ New run: seed 42, Red Deck, White Stake."


def test_the_deck_must_come_before_the_stake():
    _, out = _run("new 42 white red")
    assert out == (
        "Error: 'white' is not a deck, and the deck comes first. Decks: decks. "
        "For no deck use '-', or write stake:white to name a stake."
    )
    session, _ = _run("new 42 - white")  # '-' is an explicit empty deck slot
    assert (session.state.deck_id, session.state.stake) == (None, "white")


def test_a_random_seed_is_chosen_and_printed_when_none_is_given():
    session = Session(store=STORE)
    engine = build_engine()
    out = "\n".join(render(engine.run_command(session, "new red white")))
    seed = session.seed
    assert isinstance(seed, int) and seed > 0
    assert out.splitlines()[0] == f"✓ New run: seed {seed}, Red Deck, White Stake."
    assert session.state.deck_id == "red"


def test_unknown_words_are_named_in_the_error():
    _, out = _run("new 42 - zebra")
    assert out == "Error: 'zebra' is not a stake. Stakes: stakes."
    _, out = _run("new 42 purple zebra")
    assert out.startswith("Error: 'purple' is not a deck, and the deck comes first.")
    _, out = _run("new 42 deck:nope")
    assert out == "Error: Unknown deck 'nope'. List them with: difficulty"


def test_difficulty_lists_the_stakes_in_game_order():
    session = Session(store=STORE)
    out = render(build_engine().run_command(session, "diff"))
    stakes = out[out.index(next(line for line in out if line.startswith("Stakes"))) + 1 :]
    assert [line.split()[0] for line in stakes] == [
        "white",
        "red",
        "green",
        "black",
        "blue",
        "purple",
        "orange",
        "gold",
    ]


def _sticker_sets(stake, draws=1500):
    state = started_run(11, STORE, stake=stake)
    seen: set[str] = set()
    for i in range(draws):
        stickers, state = modifiers.roll_stickers(state, STORE, f"shop/test={i}", "joker")
        seen.update(stickers)
    return seen


def test_each_sticker_appears_only_from_its_stake_up():
    assert _sticker_sets("white") == set()
    assert _sticker_sets("green") == set()  # Green has no sticker
    assert _sticker_sets("black") == {"eternal"}
    assert _sticker_sets("blue") == {"eternal"}  # Blue adds no sticker: stakes accumulate
    assert _sticker_sets("orange") == {"eternal", "perishable"}
    assert _sticker_sets("gold") == {"eternal", "perishable", "rental"}
