"""Reserved Parking pays for each face card held when a hand is played, never at round end."""
from __future__ import annotations

from dataclasses import replace

from balatro.actions import PlayCards, SelectBlind
from balatro.content.loader import load_content
from balatro.engine import new_run, step
from balatro.jokers import make_joker
from tests.helpers import card

STORE = load_content()
SEEDS = range(40)
# The two played cards score; the held cards are KS and QH (face) and 9C (not a face card).
PLAYED = ("2S", "3H")
HELD = ("KS", "QH", "9C")


def _run_with_parking(seed: int, target_chips: int | None = None):
    state = step(new_run(seed, STORE), STORE, SelectBlind()).state
    round_ = replace(state.round, hand=tuple(card(t) for t in PLAYED + HELD))
    if target_chips is not None:
        round_ = replace(round_, blind=replace(round_.blind, target_chips=target_chips))
    return replace(state, round=round_, jokers=(make_joker("reserved_parking"),), money=100)


def _parking_steps(steps):
    return [s for s in steps if "reserved_parking" in s.source]


def test_held_face_cards_pay_on_each_hand_played() -> None:
    paid_hands = 0
    for seed in SEEDS:
        state = _run_with_parking(seed)
        result = step(state, STORE, PlayCards((0, 1)))
        parking = _parking_steps(result.info["steps"])
        # One $1 per successful roll, one per face card held (KS and QH at most).
        assert result.state.money - state.money == len(parking)
        assert len(parking) <= 2
        assert all(s.source.startswith("joker:reserved_parking:held:") for s in parking)
        paid_hands += bool(parking)
    assert paid_hands > 0


def test_each_hand_rolls_again_for_the_same_held_cards() -> None:
    """The same held face cards roll on every hand played, so later hands pay too."""
    paid_later = 0
    for seed in SEEDS:
        state = _run_with_parking(seed)
        first = step(state, STORE, PlayCards((0, 1)))
        # Restore the same hand, as if the next hand were drawn with the same held cards.
        hand = tuple(card(t) for t in PLAYED + HELD)
        second_start = replace(first.state, round=replace(first.state.round, hand=hand))
        second = step(second_start, STORE, PlayCards((0, 1)))
        paid_later += bool(_parking_steps(second.info["steps"]))
    assert paid_later > 0


def test_round_end_cash_out_has_no_reserved_parking_money() -> None:
    state = _run_with_parking(3, target_chips=1)  # any scoring hand wins the round
    result = step(state, STORE, PlayCards((0, 1)))
    assert result.state.phase.name == "SHOP"
    assert not any("parking" in label.lower() for label, _ in result.info.get("cash_out", []))
