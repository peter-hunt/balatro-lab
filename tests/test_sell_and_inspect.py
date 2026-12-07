"""Sell prices with discounts, editions, Rental and legendary jokers; the universal `sell`
command; `inspect` (detailed joker and deck); and the `score` preview."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import shop
from balatro.actions import SellConsumable, SellJoker
from balatro.cli import Session, build_engine, render
from balatro.cli.render import with_sidebar
from balatro.content.loader import load_content
from balatro.engine import legal_actions
from balatro.enums import Phase
from balatro.jokers import make_joker, sell_values
from balatro.state import ShopState
from tests.helpers import started_run

STORE = load_content()


def _shop(state, jokers=(), consumables=(), money=0, vouchers=frozenset()):
    return replace(
        state,
        phase=Phase.SHOP,
        round=None,
        money=money,
        jokers=tuple(jokers),
        consumables=tuple(consumables),
        vouchers=vouchers,
        shop=ShopState(offers=(None, None), reroll_cost=5, random_slots=0),
    )


def _run(engine, session, text):
    return "\n".join(render(with_sidebar(engine.run_command(session, text), session.state)))


# --- sell prices ---------------------------------------------------------------------------


def test_foil_joker_sells_for_half_its_price_with_the_edition_cost():
    # joker costs 2, Foil adds $2: price 4, sells for 2
    state = _shop(started_run(3, STORE), [make_joker("joker", edition="foil")])
    price = shop.sell_price(state, STORE, 0)
    assert (price.list_price, price.discounted, price.half, price.bonus, price.total) == (
        4,
        4,
        2,
        0,
        2,
    )
    assert shop.sell_value(state, STORE, 0) == 2


def test_liquidation_halves_the_sell_value_and_sell_bonus_is_not_discounted():
    # joker costs 2 with Foil +2 = 4; Liquidation makes it 2, sells for 1; bonus 3 stays 3
    foil = replace(make_joker("joker", edition="foil"), sell_bonus=3)
    state = _shop(started_run(3, STORE), [foil], vouchers=frozenset({"liquidation"}))
    price = shop.sell_price(state, STORE, 0)
    assert price.discounted == 2
    assert price.half == 1
    assert price.total == 4


def test_rental_joker_sells_for_the_rental_price_not_its_full_cost():
    state = _shop(started_run(3, STORE), [make_joker("joker", stickers=("rental",))])
    assert shop.sell_price(state, STORE, 0).list_price == 1
    assert shop.sell_value(state, STORE, 0) == 1


def test_a_legendary_joker_sells_for_half_its_base_cost_without_crashing():
    state = _shop(started_run(3, STORE), [make_joker("canio")])
    price = shop.sell_price(state, STORE, 0)
    assert price.list_price == 20  # docs/shop.md: legendary base cost $20
    assert shop.sell_value(state, STORE, 0) == 10
    sold = shop.sell_joker(state, STORE, 0)
    assert sold.jokers == () and sold.money == 10


def test_engine_sell_values_match_what_selling_pays_under_a_discount():
    state = _shop(
        started_run(3, STORE),
        [make_joker("joker", edition="foil"), make_joker("joker")],
        vouchers=frozenset({"liquidation"}),
    )
    assert shop.sell_values(state, STORE) == tuple(
        shop.sell_value(state, STORE, slot) for slot in range(2)
    )
    # Before discounts (jokers.sell_values, used for the undiscounted view), half of 4 and 2.
    assert sell_values(state.jokers, STORE) == (2, 1)


# --- the universal sell command ------------------------------------------------------------


def test_sell_with_a_kind_sells_a_joker_or_a_consumable_and_the_bare_slot_is_a_joker():
    engine = build_engine()
    state = _shop(started_run(3, STORE), [make_joker("joker")], consumables=("the_fool",))
    session = Session(store=STORE, state=state)
    legal = legal_actions(session.state, STORE)
    assert SellJoker(0) in legal and SellConsumable(0) in legal
    out = _run(engine, session, "sell consumable 1")
    assert session.state.consumables == ()
    assert "Sold The Fool" in out
    _run(engine, session, "sell 1")
    assert session.state.jokers == ()


def test_sell_joker_keyword_matches_the_bare_form():
    engine = build_engine()
    session = Session(store=STORE, state=_shop(started_run(3, STORE), [make_joker("joker")]))
    _run(engine, session, "sell joker 1")
    assert session.state.jokers == ()


def test_sell_rejects_an_unknown_kind_and_a_missing_slot():
    engine = build_engine()
    session = Session(store=STORE, state=_shop(started_run(3, STORE), [make_joker("joker")]))
    assert "Expected joker (j) or consumable (c)" in _run(engine, session, "sell planet 1")
    assert "count from 1" in _run(engine, session, "sell 0")
    assert len(session.state.jokers) == 1


# --- inspect -------------------------------------------------------------------------------


def test_inspect_joker_shows_price_sell_value_state_and_full_text():
    engine = build_engine()
    joker = make_joker("joker", edition="foil", stickers=())
    state = _shop(started_run(3, STORE), [joker], money=0, vouchers=frozenset({"liquidation"}))
    out = _run(engine, Session(store=STORE, state=state), "inspect joker 1")
    assert "Edition: Foil" in out
    assert "Price: $2 ($4 before discounts)" in out
    assert "Sells for: $1 (half the price)" in out
    assert "+4 Mult" in out


def test_inspect_joker_reports_a_missing_slot():
    engine = build_engine()
    session = Session(store=STORE, state=_shop(started_run(3, STORE), [make_joker("joker")]))
    assert "No joker in slot 4" in _run(engine, session, "inspect joker 4")


def test_inspect_deck_lists_the_whole_run_deck_with_its_size():
    engine = build_engine()
    session = Session(store=STORE, state=started_run(3, STORE))
    out = _run(engine, session, "inspect deck")
    assert "Deck 52 playing cards in the run" in out
    assert "Draw pile 44, hand 8, discarded 0" in out


def test_inspect_needs_a_known_kind():
    engine = build_engine()
    session = Session(store=STORE, state=started_run(3, STORE))
    assert "View what?" in _run(engine, session, "inspect hand 0")


# --- score preview -------------------------------------------------------------------------


@pytest.mark.parametrize("jokers", [(), ("joker", "joker")])
def test_score_preview_ignores_jokers_and_is_repeatable(jokers):
    engine = build_engine()
    state = _shop(started_run(3, STORE), [make_joker(j) for j in jokers])
    session = Session(store=STORE, state=state)
    first = _run(engine, session, "score AH KH QH JH 10H")
    second = _run(engine, session, "score AH KH QH JH 10H")
    assert first == second
    assert "Straight Flush: 1208 points" in first
    assert "jokers and random effects are not counted" in first
