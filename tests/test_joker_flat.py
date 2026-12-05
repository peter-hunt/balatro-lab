"""Flat bonus jokers (M4 family 1) and the passive rule jokers: hand size, discards, rerolls,
Pareidolia, Splash, and the detection rules Four Fingers, Shortcut and Smeared Joker."""
from __future__ import annotations

import pytest

from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import eval_rules_for, initial_hand_levels
from balatro.enums import HandType, Rank, Suit
from balatro.hands import contained_hands, evaluate
from balatro.jokers import (
    JokerContext,
    PassiveMods,
    apply_updates,
    bind_jokers,
    fire,
    make_joker,
    passive_total,
)
from balatro.scoring import score_hand
from tests.helpers import cards

STORE = load_content()
_PASSIVE_CTX = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=0)
CTX = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=1)


def run(owned, played, held=(), **ctx_fields):  # type: ignore[no-untyped-def]
    """Score one hand with these owned jokers (JokerInstances, slot order)."""
    played_cards = cards(*played)
    held_cards = cards(*held)
    bound = bind_jokers(owned, STORE)
    rules = eval_rules_for(bound)
    hand = evaluate(played_cards, rules)
    fields = dict(
        smeared=passive_total(bound, _PASSIVE_CTX).smeared,
        hands_left=3,
        discards_left=0,
        ante=1,
        joker_count=len(owned),
        hand_type=hand.hand_type,
        contained=contained_hands(played_cards, rules),
        jokers=tuple(owned),
        held=tuple(held_cards),
    )
    fields.update(ctx_fields)
    return score_hand(
        played_cards,
        hand,
        initial_hand_levels(STORE),
        bound,
        JokerContext(**fields),
        STORE,
        held=held_cards,
    )


def ids(*joker_ids: str):  # type: ignore[no-untyped-def]
    return tuple(make_joker(joker_id) for joker_id in joker_ids)


PAIR = ["2H", "2S", "5C"]  # a pair of twos, one card not scoring
# The plain score of PAIR: its chips include the scoring cards' own chips.
PAIR_CHIPS = run((), PAIR).chips
PAIR_MULT = run((), PAIR).mult


def test_joker_stencil_counts_itself_as_an_empty_slot():
    # Only Stencil owned in 5 slots: 4 empty slots plus itself, so X5.
    b = run(ids("joker_stencil"), PAIR, empty_slots=4)
    assert b.mult == PAIR_MULT * 5


def test_half_joker_only_for_three_or_fewer_cards():
    assert run(ids("half_joker"), PAIR).mult == PAIR_MULT + 20
    four = ["2H", "2S", "5C", "9D"]
    assert run(ids("half_joker"), four).mult == PAIR_MULT


def test_banner_gives_thirty_chips_per_remaining_discard():
    assert run(ids("banner"), PAIR, discards_left=3).chips == PAIR_CHIPS + 90
    assert run(ids("banner"), PAIR, discards_left=0).chips == PAIR_CHIPS


def test_mystic_summit_needs_zero_discards():
    assert run(ids("mystic_summit"), PAIR, discards_left=0).mult == PAIR_MULT + 15
    assert run(ids("mystic_summit"), PAIR, discards_left=1).mult == PAIR_MULT


def test_abstract_joker_counts_every_joker_including_itself():
    owned = ids("abstract_joker", "joker")  # Abstract: 2 jokers x3; Joker: +4
    assert run(owned, PAIR).mult == PAIR_MULT + 6 + 4


def test_drivers_license_needs_sixteen_enhanced_cards_in_the_deck():
    enhanced = Card(Rank.TWO, Suit.HEARTS, enhancement="bonus")
    plain = Card(Rank.TWO, Suit.HEARTS)
    sixteen = (enhanced,) * 16 + (plain,) * 10
    fifteen = (enhanced,) * 15 + (plain,) * 10
    assert run(ids("drivers_license"), PAIR, full_deck=sixteen).mult == PAIR_MULT * 3
    assert run(ids("drivers_license"), PAIR, full_deck=fifteen).mult == PAIR_MULT


def test_bootstraps_gives_two_mult_per_five_dollars():
    assert run(ids("bootstraps"), PAIR, money=12).mult == PAIR_MULT + 4
    assert run(ids("bootstraps"), PAIR, money=4).mult == PAIR_MULT


def test_stuntman_gives_chips_and_takes_two_hand_size():
    b = run(ids("stuntman"), PAIR)
    assert b.chips == PAIR_CHIPS + 250
    mods = passive_total(bind_jokers(ids("stuntman"), STORE), CTX)
    assert mods.hand_size == -2


def test_loyalty_card_is_x4_on_every_sixth_hand():
    owned = ids("loyalty_card")
    for hand_number in range(1, 13):
        b = run(owned, PAIR)
        expected = PAIR_MULT * 4 if hand_number % 6 == 0 else PAIR_MULT
        assert b.mult == expected, hand_number
        owned = apply_updates(owned, b.joker_updates)


# --- passive rule jokers ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("joker_id", "expected"),
    [
        ("juggler", PassiveMods(hand_size=1)),
        ("drunkard", PassiveMods(discards=1)),
        ("merry_andy", PassiveMods(discards=3, hand_size=-1)),
        ("troubadour", PassiveMods(hand_size=2, hands=-1)),
        ("chaos_the_clown", PassiveMods(free_rerolls=1)),
        ("pareidolia", PassiveMods(pareidolia=True)),
        ("splash", PassiveMods(splash=True)),
        ("smeared_joker", PassiveMods(smeared=True)),
    ],
)
def test_passive_jokers_change_the_standing_rules(joker_id, expected):
    assert passive_total(bind_jokers(ids(joker_id), STORE), CTX) == expected


def test_turtle_bean_shrinks_each_round_and_leaves_after_five():
    owned = ids("turtle_bean")
    assert passive_total(bind_jokers(owned, STORE), CTX).hand_size == 5
    for round_number in range(1, 5):
        result = fire(owned, STORE, lambda j: j.on_round_end(CTX))
        owned = result.jokers
        assert len(owned) == 1
        assert passive_total(bind_jokers(owned, STORE), CTX).hand_size == 5 - round_number
    assert fire(owned, STORE, lambda j: j.on_round_end(CTX)).jokers == ()


def test_four_fingers_makes_a_flush_of_four():
    four_hearts = ["2H", "5H", "7H", "9H"]
    assert run((), four_hearts).hand_type is HandType.HIGH_CARD
    assert run(ids("four_fingers"), four_hearts).hand_type is HandType.FLUSH


def test_shortcut_allows_one_rank_gap_in_a_straight():
    gapped = ["10S", "8H", "6C", "5D", "3S"]  # 10 8 6 5 3
    assert run((), gapped).hand_type is HandType.HIGH_CARD
    assert run(ids("shortcut"), gapped).hand_type is HandType.STRAIGHT


def test_smeared_joker_merges_red_and_black_suits_for_flushes():
    mixed_red = ["2H", "5D", "9H", "JD", "KH"]
    assert run((), mixed_red).hand_type is HandType.HIGH_CARD
    assert run(ids("smeared_joker"), mixed_red).hand_type is HandType.FLUSH


def test_smeared_joker_makes_a_mixed_red_hand_count_as_one_suit_for_suit_jokers():
    # Greedy Joker (Diamonds) also pays on Hearts under Smeared Joker: the pair's 2H scores too.
    played = ["2H", "2D"]
    plain = run(ids("greedy_joker"), played)
    smeared = run(ids("greedy_joker", "smeared_joker"), played)
    assert smeared.mult - plain.mult == 3
