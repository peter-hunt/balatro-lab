from __future__ import annotations

from balatro.cards import Card, Deck
from balatro.enums import Rank, Suit
from balatro.rng import RngState
from tests.helpers import card


def test_standard_deck_has_52_unique_cards():
    deck = Deck.standard()
    assert len(deck) == 52
    assert len(set(deck.cards)) == 52


def test_chip_values():
    assert card("AS").chips() == 11
    assert card("KH").chips() == 10
    assert card("QD").chips() == 10
    assert card("JC").chips() == 10
    assert card("10S").chips() == 10
    assert card("7H").chips() == 7


def test_draw_takes_from_top_and_clamps():
    deck = Deck.standard()
    drawn, rest = deck.draw(8)
    assert drawn == deck.cards[:8]
    assert len(rest) == 44
    drawn, rest = Deck((Card(Rank.TWO, Suit.CLUBS),)).draw(5)
    assert len(drawn) == 1 and len(rest) == 0


def test_shuffled_keeps_cards_and_is_seeded():
    deck = Deck.standard()
    a, _ = deck.shuffled(RngState.from_seed(9), "shuffle")
    b, _ = deck.shuffled(RngState.from_seed(9), "shuffle")
    assert a == b
    assert set(a.cards) == set(deck.cards)
