"""Purple Seal: a Tarot for each sealed card discarded, while a consumable slot is free."""
from __future__ import annotations

from dataclasses import replace

from balatro.actions import Discard
from balatro.content.loader import load_content
from balatro.engine import step
from tests.helpers import card, started_run

STORE = load_content()


def _state_with_hand(*texts: str, seals: dict[int, str]):  # type: ignore[no-untyped-def]
    state = started_run(1, STORE)
    hand = tuple(card(t, seal=seals.get(i)) for i, t in enumerate(texts))
    return replace(state, round=replace(state.round, hand=hand), consumables=())


def test_one_purple_card_discarded_gives_one_tarot() -> None:
    state = _state_with_hand("2C", "3D", "4H", "5S", "6C", seals={0: "purple"})
    after = step(state, STORE, Discard((0, 1))).state
    assert len(after.consumables) == 1
    assert after.consumables[0] in STORE.tarots


def test_several_purple_cards_in_one_discard_each_give_a_tarot() -> None:
    state = _state_with_hand("2C", "3D", "4H", "5S", "6C", seals={0: "purple", 1: "purple"})
    state = replace(state, rules=replace(state.rules, consumable_slots=3))
    after = step(state, STORE, Discard((0, 1, 2))).state
    assert len(after.consumables) == 2


def test_purple_tarots_stop_when_the_slots_are_full() -> None:
    state = _state_with_hand("2C", "3D", "4H", "5S", "6C", seals={0: "purple", 1: "purple"})
    assert state.rules.consumable_slots == 2
    state = replace(state, consumables=("the_fool",))
    after = step(state, STORE, Discard((0, 1))).state
    assert len(after.consumables) == 2  # one free slot, so only one of the two cards pays


def test_unsealed_discards_create_nothing() -> None:
    state = _state_with_hand("2C", "3D", "4H", "5S", "6C", seals={})
    assert step(state, STORE, Discard((0, 1))).state.consumables == ()
