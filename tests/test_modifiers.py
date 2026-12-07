"""Shop and pack joker editions and stickers: odds from the wiki, stake gates, prices."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import modifiers
from balatro.cli import Session, build_engine, render
from balatro.content.loader import load_content
from balatro.jokers import make_joker
from balatro.packs import can_pick
from balatro.state import PackChoice
from tests.helpers import started_run

STORE = load_content()


def _state(stake="white", vouchers=frozenset()):
    state = started_run(11, STORE, stake=stake)
    return replace(state, vouchers=vouchers)


def test_base_edition_rate_is_the_rest_of_the_wiki_odds():
    state = _state()
    counts: dict[str, int] = {}
    for i in range(4000):
        edition, state = modifiers.roll_edition(state, f"shop/test={i}")
        counts[edition] = counts.get(edition, 0) + 1
    assert counts["base"] / 4000 == pytest.approx(0.96, abs=0.02)
    assert 0.01 < counts["foil"] / 4000 < 0.03  # wiki: 2%


def test_hone_and_glow_up_raise_the_edition_rates():
    assert modifiers._edition_rates(_state()) == (0.3, 1.4, 2.0)
    hone = _state(vouchers=frozenset({"hone"}))
    assert modifiers._edition_rates(hone) == (0.9, 2.8, 4.0)
    glow = _state(vouchers=frozenset({"hone", "glow_up"}))
    assert modifiers._edition_rates(glow) == (2.1, 5.6, 8.0)


def test_white_stake_offers_no_stickers():
    state = _state("white")
    for i in range(200):
        stickers, state = modifiers.roll_stickers(state, STORE, f"shop/test={i}", "joker")
        assert stickers == ()


def test_black_stake_gives_eternal_about_30_percent_and_never_perishable():
    state = _state("black")
    seen: dict[str, int] = {"eternal": 0, "perishable": 0}
    for i in range(2000):
        stickers, state = modifiers.roll_stickers(state, STORE, f"shop/test={i}", "joker")
        assert len(stickers) <= 1 or "rental" in stickers
        for s in stickers:
            if s in seen:
                seen[s] += 1
    assert seen["perishable"] == 0  # Perishable needs Orange
    assert 0.25 < seen["eternal"] / 2000 < 0.35


def test_gold_stake_can_give_eternal_perishable_and_rental_but_never_eternal_with_perishable():
    state = _state("gold")
    seen_rental = 0
    for i in range(2000):
        stickers, state = modifiers.roll_stickers(state, STORE, f"shop/test={i}", "joker")
        assert not {"eternal", "perishable"} <= set(stickers)
        seen_rental += "rental" in stickers
    assert 0.25 < seen_rental / 2000 < 0.35


def test_excluded_jokers_never_get_the_sticker():
    state = _state("gold")
    for i in range(300):
        stickers, state = modifiers.roll_stickers(state, STORE, f"shop/test={i}", "gros_michel")
        assert "eternal" not in stickers  # Gros Michel is on the Eternal exclusion list


def test_rental_list_price_is_the_sticker_price_and_editions_add_their_cost():
    assert modifiers.list_price(STORE, "joker", "base", ("rental",)) == 1
    base = STORE.jokers["joker"].cost
    assert modifiers.list_price(STORE, "joker", "foil", ()) == base + 2
    assert modifiers.list_price(STORE, "joker", "negative", ()) == base + 5


def test_a_negative_pack_joker_is_pickable_with_full_slots():
    state = _state()
    full = replace(state, jokers=tuple(make_joker("joker") for _ in range(5)))
    negative = PackChoice("joker", "joker", "none", 0, edition="negative")
    plain = PackChoice("joker", "joker", "none", 0)
    assert can_pick(full, negative)
    assert not can_pick(full, plain)


def test_unknown_stake_is_rejected():
    with pytest.raises(ValueError, match="unknown stake"):
        started_run(11, STORE, stake="nope")


def test_deck_lists_the_cards_left_by_suit():
    session = Session(store=STORE)
    engine = build_engine()
    engine.run_command(session, "new 42")
    engine.run_command(session, "select")
    plain = "\n".join(render(engine.run_command(session, "deck")))
    assert plain.splitlines()[0] == "Deck 44 left to draw of 52 (deck all: the whole deck)"
    assert len(plain.splitlines()) == 5  # header plus the four suits, each with cards left
    assert "♠" in plain and "x" in plain


def test_deck_outside_a_blind_and_deck_all_show_the_whole_deck():
    session = Session(store=STORE)
    engine = build_engine()
    engine.run_command(session, "new 42")
    session.state = replace(session.state, round=None)
    out = render(engine.run_command(session, "deck"))
    assert out[0] == "Deck 52 playing cards in the run"
    engine.run_command(session, "new 42")
    engine.run_command(session, "select")
    out = render(engine.run_command(session, "deck all"))
    assert out[:2] == ["Deck 52 playing cards in the run", "  Draw pile 44, hand 8, discarded 0"]
    assert "Error" in "\n".join(render(engine.run_command(session, "deck x")))
