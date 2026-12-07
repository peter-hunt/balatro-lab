"""CLI conveniences: short names and prefixes, bare numbers, grouped help, specific errors,
undo, score by position, view targets, the sidebar rule, and pack and shop text."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro.cli import Session, build_engine, render
from balatro.cli.app import run_command
from balatro.content.loader import load_content
from balatro.enums import Phase
from balatro.state import Offer, PackChoice, PackState, ShopState
from tests.helpers import card, started_run

STORE = load_content()


def _out(session: Session, text: str, engine=None) -> str:
    return "\n".join(render(run_command(engine or build_engine(), session, text)))


@pytest.fixture
def blind() -> Session:
    """A session in the first small blind, hand in deal order."""
    return Session(store=STORE, state=started_run(42, STORE), sort_mode="off")


def _shop(offers, consumables=(), money=10) -> Session:
    state = replace(
        started_run(1, STORE),
        phase=Phase.SHOP,
        round=None,
        money=money,
        consumables=tuple(consumables),
        shop=ShopState(offers=tuple(offers), reroll_cost=5, random_slots=2),
    )
    return Session(store=STORE, state=state)


def _pack(choices, hand=(), consumables=()) -> Session:
    session = _shop([None, None, None, None, None], consumables)
    pack = PackState(
        pack_id="arcana_normal",
        choices=tuple(choices),
        picks_remaining=1,
        return_phase=Phase.SHOP,
        hand=tuple(hand),
    )
    session.state = replace(session.state, pack=pack)
    return session


# --- short names, prefixes and bare numbers ---------------------------------------------------


def test_short_names_and_unique_prefixes_run_the_full_command(blind):
    assert "✓ Played" in _out(blind, "p 1 2")
    assert "✓ Discarded" in _out(blind, "disc 1")


def test_an_ambiguous_prefix_lists_the_candidates(blind):
    assert _out(blind, "se 1") == "Error: 'se' could be: select, sell"


def test_a_number_alone_picks_from_an_open_pack_with_its_targets():
    hand = (card("2H"), card("3H"), card("4H"))
    session = _pack([PackChoice("tarot", "the_moon", "hand", 3)], hand)
    out = _out(session, "1 1 3")
    assert "✓ Used The Moon on" in out
    assert session.state.pack is None


def test_a_number_alone_outside_a_pack_is_explained(blind):
    assert "A number alone picks from an open pack" in _out(blind, "3")


def test_quickbuy_makes_a_number_alone_buy_in_the_shop():
    session = _shop([Offer("planet", "mercury", 3)])
    engine = build_engine()
    assert "A number alone" in _out(session, "1", engine)
    _out(session, "quickbuy on", engine)
    assert "✓ Bought Mercury" in _out(session, "1", engine)


def test_old_spellings_still_work_but_are_not_listed():
    session = _shop([None], consumables=["mercury"])
    assert "✓ Sold Mercury" in _out(session, "sellconsumable 1")
    assert "sellconsumable" not in _out(session, "help")


# --- help -------------------------------------------------------------------------------------


def test_help_groups_commands_with_their_short_names():
    out = _out(Session(store=STORE), "help")
    lines = out.splitlines()
    for group in ("Run", "Blind select", "Blind", "Shop", "Pack", "Info", "Lab", "Other"):
        assert group in lines
    assert "play (p)" in out and "state (st, list, ls)" in out


def _group(out: str, name: str) -> list[str]:
    lines = out.splitlines()
    start = lines.index(name) + 1
    end = lines.index("", start)
    return [line.split()[0] for line in lines[start:end]]


def test_difficulty_lists_every_deck_and_stake_and_the_old_names_still_work():
    out = _out(Session(store=STORE), "diff")
    assert "red" in out and "erratic" in out and "gold" in out
    assert "Unlock" not in out  # every deck and stake can be chosen (Q29)
    for old in ("decks", "stakes", "difficulty"):
        assert _out(Session(store=STORE), old) == out


def test_view_replaces_inspect_and_inspect_still_works(blind):
    assert _out(blind, "v card 1") == _out(blind, "inspect card 1") == _out(blind, "i card 1")
    help_text = _out(Session(store=STORE), "help")
    assert "view (v)" in help_text and "inspect" not in help_text


def test_consumables_lists_each_with_its_text():
    session = _shop([None], consumables=["strength"])
    out = _out(session, "cons")
    assert out.splitlines()[0] == "Consumables 1/2"
    assert "Strength" in out and "Raises the rank of up to 2 selected cards by 1" in out
    assert _out(_shop([None]), "consumables") == "No consumables."


def test_help_lists_each_command_where_it_is_used():
    out = _out(Session(store=STORE), "help")
    assert "sort" in _group(out, "Blind")
    assert _group(out, "Lab") == ["undo", "quickbuy"]
    assert "reroll" in _group(out, "Shop") and "reroll" in _group(out, "Blind select")
    assert _group(out, "Pack") == ["pick", "skip"]  # its own command first, then the shared one
    assert "Typing less" in out.splitlines()


def test_help_for_one_command_and_bad_arguments_show_usage_not_types():
    out = _out(Session(store=STORE), "help sell")
    assert "sell j|c <slot>" in out and ":int" not in out
    assert _out(Session(store=STORE), "play") == "Usage:\n  play <pos>..."


# --- specific errors --------------------------------------------------------------------------


def test_shop_errors_name_the_problem():
    session = _shop([Offer("planet", "mercury", 3), None], money=1)
    assert _out(session, "buy 9") == "Error: No offer in slot 9 (the shop has 2)"
    assert _out(session, "buy 2") == "Error: Slot 2 is empty"
    assert _out(session, "buy 1") == "Error: Mercury costs $3; you have $1"
    assert _out(session, "sell 1") == "Error: No joker in slot 1 (you hold 0)"
    assert _out(session, "discard 1") == "Error: Cards are played and discarded during a blind"
    assert "nothing to skip" in _out(session, "skip")


def test_a_tarot_with_targets_used_in_the_shop_says_to_wait_for_a_blind():
    session = _shop([None], consumables=["strength"])
    assert _out(session, "use 1") == (
        "Error: Strength acts on cards in your hand: use it during a blind"
    )


def test_a_tarot_with_the_wrong_number_of_targets_says_how_many(blind):
    blind.state = replace(blind.state, consumables=("the_moon",))
    assert _out(blind, "use 1 1 2 3 4") == (
        "Error: The Moon needs 1 to 3 cards from your hand, got 4"
    )


def test_a_finished_run_says_so_instead_of_not_legal(blind):
    blind.state = replace(blind.state, phase=Phase.LOST)
    assert _out(blind, "play 1") == (
        "Error: The run is over (lost at Ante 1). Start a new one with: new"
    )


# --- undo, score, view ------------------------------------------------------------------------


def test_undo_restores_the_state_and_the_history(blind):
    before = blind.state
    _out(blind, "play 1 2")
    assert blind.state != before and len(blind.history) == 1
    assert "✓ Undid the last action: play 1 2." in _out(blind, "undo")
    assert blind.state == before and blind.history == []
    assert _out(blind, "undo") == "Error: Nothing to undo"


def test_score_by_hand_position_previews_without_playing(blind):
    assert "points" in _out(blind, "score AH AS")
    out = _out(blind, "score 1 2")
    assert "points" in out and blind.state.round.hands_left == 4


def test_inspect_consumable_shop_pack_and_card():
    session = _shop([Offer("tarot", "strength", 3)], consumables=["the_moon"])
    out = _out(session, "i c 1")
    assert "Converts up to 3 selected cards to Clubs" in out and "1 to 3 cards" in out
    assert "Raises the rank" in _out(session, "view shop 1")
    steel = card("5S", enhancement="steel", seal="red")
    session = _pack([PackChoice("playing_card", "", "none", card=steel)])
    out = _out(session, "view pack 1")
    assert "Enhancement: Steel" in out and "Seal: Red" in out


# --- display ----------------------------------------------------------------------------------


def test_the_sidebar_follows_actions_and_state_but_not_errors_or_lookups(blind):
    engine = build_engine()
    assert _out(blind, "hands", engine).startswith("Hand")
    assert _out(blind, "play 9", engine).startswith("Error")
    assert _out(blind, "state", engine).startswith("Money $4 · Hands 4")
    assert _out(blind, "play 1", engine).startswith("Money $4 · Hands 3")


def test_entering_a_blind_and_state_list_the_blind_controls(blind):
    blind.state = replace(blind.state, phase=Phase.BLIND_SELECT, round=None)
    entered = _out(blind, "select")
    assert "play (p) N..." in entered and "discard (d) N..." in entered
    assert "use (u)" not in entered  # no consumable held
    assert "play (p) N..." in _out(blind, "state")


def test_shop_controls_show_their_short_names():
    out = _out(_shop([Offer("tarot", "strength", 3)]), "state")
    assert "buy (b) N" in out and "leave (l)" in out and "reroll (r)" in out


def test_the_pack_example_with_targets_shows_only_when_a_choice_needs_them():
    tarot = PackChoice("tarot", "the_moon", "hand", 3)
    planet = PackChoice("planet", "pluto", "none")
    assert "N 1 3" in _out(_pack([tarot], (card("2H"),)), "state")
    assert "N 1 3" not in _out(_pack([planet]), "state")


def test_shop_and_pack_items_show_what_they_do():
    session = _shop([Offer("tarot", "strength", 3), Offer("pack", "arcana_normal", 4)])
    out = _out(session, "state")
    assert "Raises the rank of up to 2 selected cards by 1" in out
    assert "Choose 1 of 3 Tarot cards, used at once" in out


def test_an_up_to_tarot_in_a_pack_says_up_to_and_standard_cards_show_modifiers():
    hand = (card("2H"), card("3H"))
    gold = card("7D", enhancement="gold")
    choices = [
        PackChoice("tarot", "the_moon", "hand", 3),
        PackChoice("playing_card", "", "none", card=gold),
    ]
    session = _pack(choices, hand)
    out = _out(session, "state")
    assert "Select 1 to 3 cards from the cards above" in out
    assert "7♦  (Gold)" in out


def test_emptied_shop_slots_say_sold_opened_or_redeemed():
    session = _shop([None, None, None, None, None])
    out = _out(session, "state")
    assert " 1  Sold" in out and " 3  Opened" in out and " 5  Redeemed" in out


def test_a_tarot_that_creates_cards_says_what_it_created():
    session = _shop([None], consumables=["the_high_priestess"])
    out = _out(session, "use 1")
    assert "✓ Used The High Priestess." in out and "✓ Created " in out
    assert "Consumables 2/2" in out


def test_unlocks_reset_is_not_an_error(tmp_path):
    session = Session(store=STORE, state=started_run(1, STORE), profile_path=tmp_path / "p.json")
    assert _out(session, "unlocks reset").startswith("✓ Profile cleared")
