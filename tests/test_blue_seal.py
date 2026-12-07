"""Blue Seal: a won round gives the last played hand's Planet for each Blue card held."""
from __future__ import annotations

from dataclasses import replace

from balatro.actions import PlayCards
from balatro.content.loader import load_content
from balatro.engine import step
from tests.helpers import card, started_run

STORE = load_content()


def _won_with(seals: dict[int, str], consumables: tuple[str, ...] = ()):  # type: ignore[no-untyped-def]
    state = started_run(1, STORE)
    codes = ("AS", "AH", "2C", "3D", "5H", "7C", "9D", "KC")
    hand = tuple(card(t, seal=seals.get(i)) for i, t in enumerate(codes))
    r = replace(state.round, hand=hand, chips_scored=10**6 - 1)
    state = replace(state, round=r, consumables=consumables, jokers=())
    return step(state, STORE, PlayCards((0, 1))).state  # a Pair of aces


def test_blue_card_held_gives_planet_of_last_hand() -> None:
    after = _won_with({5: "blue"})
    assert after.consumables == ("mercury",)  # Pair


def test_two_blue_cards_fill_free_slots_only() -> None:
    after = _won_with({5: "blue", 6: "blue", 7: "blue"})
    assert len(after.consumables) == 2  # two consumable slots


def test_played_blue_card_does_not_count() -> None:
    assert _won_with({0: "blue"}).consumables == ()
