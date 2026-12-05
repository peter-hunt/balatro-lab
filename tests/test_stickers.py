"""Joker editions and stickers: scoring, debuffing, slots, Eternal, Rental, Perishable."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro.actions import SellJoker
from balatro.content.loader import load_content
from balatro.engine import initial_hand_levels, legal_actions
from balatro.hands import evaluate
from balatro.jokers import (
    JokerContext,
    bind_jokers,
    joker_slots_total,
    joker_slots_used,
    make_joker,
)
from balatro.scoring import score_hand
from balatro.shop import sell_joker
from balatro.stickers import round_end
from tests.helpers import cards, started_run

STORE = load_content()


def _steps_for(joker):
    """Step sources mapped to the running tally after that step (ScoreStep holds running totals)."""
    played = cards("10H", "10S", "2C", "4D", "7H")  # a pair: the base joker adds +4 Mult
    hand = evaluate(played)
    ctx = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=1)
    jokers = bind_jokers([joker], STORE)
    breakdown = score_hand(played, hand, initial_hand_levels(STORE), jokers, ctx, STORE)
    return {step.source: step for step in breakdown.steps}


def _edition_gain(joker, source):
    """Chips and mult the edition step added: its running tally minus the step before it."""
    played = cards("10H", "10S", "2C", "4D", "7H")
    hand = evaluate(played)
    ctx = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=1)
    jokers = bind_jokers([joker], STORE)
    steps = score_hand(played, hand, initial_hand_levels(STORE), jokers, ctx, STORE).steps
    i = [s.source for s in steps].index(source)
    return steps[i].chips - steps[i - 1].chips, steps[i].mult - steps[i - 1].mult


def test_foil_adds_its_chips_when_the_joker_scores():
    chips, mult = _edition_gain(make_joker("joker", edition="foil"), "joker:joker:edition:foil")
    assert (chips, mult) == (50, 0)


def test_holographic_adds_its_mult_when_the_joker_scores():
    chips, mult = _edition_gain(
        make_joker("joker", edition="holographic"), "joker:joker:edition:holographic"
    )
    assert (chips, mult) == (0, 10)


def test_polychrome_multiplies_mult_when_the_joker_scores():
    steps = _steps_for(make_joker("joker", edition="polychrome"))
    # The running mult before the edition is 2 (Pair) + 4 (Joker) = 6, so X1.5 gives 9.
    assert steps["joker:joker:edition:polychrome"].mult == pytest.approx(9)


def test_base_and_negative_editions_have_no_scoring_step():
    assert not any("edition" in s for s in _steps_for(make_joker("joker", edition="base")))
    assert not any("edition" in s for s in _steps_for(make_joker("joker", edition="negative")))


def test_perishable_joker_is_debuffed_after_five_rounds_and_scores_nothing():
    joker = make_joker("joker", stickers=("perishable",))
    joker = replace(joker, perish_rounds=4)
    assert "joker:joker" in _steps_for(joker)  # still active at 4 rounds
    joker = replace(joker, perish_rounds=5)
    assert "joker:joker" not in _steps_for(joker)


def test_negative_jokers_take_no_slot_and_add_one():
    negative = make_joker("joker", edition="negative")
    assert joker_slots_used([negative]) == 0
    assert joker_slots_total(5, [negative]) == 6
    assert joker_slots_used([negative, make_joker("joker")]) == 1


def test_eternal_joker_cannot_be_sold_and_is_not_offered_as_an_action():
    state = started_run(7, STORE)
    eternal = make_joker("joker", stickers=("eternal",))
    state = replace(state, jokers=(eternal,))
    with pytest.raises(ValueError, match="Eternal"):
        sell_joker(state, STORE, 0)
    assert not any(isinstance(a, SellJoker) for a in legal_actions(state))


def test_rental_charges_its_money_at_round_end_and_perishable_counts_rounds():
    state = started_run(7, STORE)
    rental = make_joker("joker", stickers=("rental",))
    perish = make_joker("joker", stickers=("perishable",))
    state = replace(state, money=10, jokers=(rental, perish))
    after, entries = round_end(state, STORE)
    assert after.money == 10 - STORE.stickers["rental"].money_per_round
    assert entries == [("Rental: Joker", -STORE.stickers["rental"].money_per_round)]
    assert after.jokers[1].perish_rounds == 1
    assert perish.perish_rounds == 0  # the original copy is not changed
