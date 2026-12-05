"""Hand-type jokers (M4 family 2): bonuses while the played hand contains a hand type, plus the
jokers that read the run's hand counts, the round's hand types, and the scoring suits.

Expectations are relative to a plain run of the same cards (no jokers), because the cards'
own chips are part of every score."""
from __future__ import annotations

from balatro.content.loader import load_content
from balatro.engine import eval_rules_for, initial_hand_levels
from balatro.enums import HandType
from balatro.hands import contained_hands, evaluate
from balatro.jokers import JokerContext, bind_jokers, make_joker, passive_total
from balatro.scoring import score_hand
from tests.helpers import cards

STORE = load_content()
_PASSIVE_CTX = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=0)


def run(owned, played, **ctx_fields):  # type: ignore[no-untyped-def]
    """Score one hand with these owned jokers (JokerInstances, slot order)."""
    played_cards = cards(*played)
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
    )
    fields.update(ctx_fields)
    return score_hand(
        played_cards, hand, initial_hand_levels(STORE), bound, JokerContext(**fields), STORE
    )


def ids(*joker_ids: str):  # type: ignore[no-untyped-def]
    return tuple(make_joker(joker_id) for joker_id in joker_ids)


# A Full House contains a Pair and a Three of a Kind, and a Two Pair.
FULL_HOUSE = ["2H", "2S", "2C", "5D", "5H"]
# A Straight Flush contains a Straight and a Flush.
STRAIGHT_FLUSH = ["5H", "6H", "7H", "8H", "9H"]
PAIR = ["2H", "2S", "5C"]
TWO_PAIR = ["2H", "2S", "5C", "5D", "9H"]
THREE = ["7H", "7S", "7C"]
STRAIGHT = ["5H", "6S", "7C", "8D", "9H"]
FLUSH = ["2H", "5H", "7H", "9H", "KH"]
FOUR = ["4H", "4S", "4C", "4D", "9H"]
HIGH = ["2H", "5S", "9C"]
FOUR_SUITS_STRAIGHT = ["2H", "3D", "4C", "5S", "6H"]


def plain(played):  # type: ignore[no-untyped-def]
    """(chips, mult) of this hand with no jokers."""
    b = run((), played)
    return b.chips, b.mult


def test_pair_jokers_fire_when_the_hand_contains_a_pair():
    chips, mult = plain(PAIR)
    assert run(ids("jolly_joker"), PAIR).mult == mult + 8
    assert run(ids("sly_joker"), PAIR).chips == chips + 50
    assert run(ids("the_duo"), PAIR).mult == mult * 2
    # A Full House contains a Pair.
    full_chips, full_mult = plain(FULL_HOUSE)
    assert run(ids("jolly_joker"), FULL_HOUSE).mult == full_mult + 8


def test_three_of_a_kind_jokers():
    chips, mult = plain(THREE)
    assert run(ids("zany_joker"), THREE).mult == mult + 12
    assert run(ids("wily_joker"), THREE).chips == chips + 100
    assert run(ids("the_trio"), THREE).mult == mult * 3


def test_two_pair_jokers_and_straight_flush_contains_its_parts():
    chips, mult = plain(TWO_PAIR)
    assert run(ids("mad_joker"), TWO_PAIR).mult == mult + 10
    assert run(ids("clever_joker"), TWO_PAIR).chips == chips + 80
    # Straight Flush: Crazy (Straight) and Droll (Flush) both fire.
    sf_chips, sf_mult = plain(STRAIGHT_FLUSH)
    b = run(ids("crazy_joker", "droll_joker"), STRAIGHT_FLUSH)
    assert b.mult == sf_mult + 12 + 10
    assert b.chips == sf_chips


def test_straight_and_flush_jokers():
    chips, mult = plain(STRAIGHT)
    assert run(ids("devious_joker"), STRAIGHT).chips == chips + 100
    assert run(ids("the_order"), STRAIGHT).mult == mult * 3
    chips, mult = plain(FLUSH)
    assert run(ids("crafty_joker"), FLUSH).chips == chips + 80
    assert run(ids("the_tribe"), FLUSH).mult == mult * 2
    assert run(ids("droll_joker"), FLUSH).mult == mult + 10


def test_the_family_needs_four_of_a_kind():
    _, mult = plain(FOUR)
    assert run(ids("the_family"), FOUR).mult == mult * 4
    _, three_mult = plain(THREE)
    assert run(ids("the_family"), THREE).mult == three_mult


def test_no_hand_type_jokers_on_a_high_card():
    assert (
        run(ids("jolly_joker", "sly_joker", "the_duo", "zany_joker"), HIGH).mult == (plain(HIGH)[1])
    )
    assert (
        run(ids("jolly_joker", "sly_joker", "the_duo", "zany_joker"), HIGH).chips
        == (plain(HIGH)[0])
    )


def test_card_sharp_needs_the_hand_type_played_earlier_this_round():
    _, mult = plain(PAIR)
    earlier = frozenset({HandType.PAIR})
    assert run(ids("card_sharp"), PAIR, round_hand_types=earlier).mult == mult * 3
    assert run(ids("card_sharp"), PAIR, round_hand_types=frozenset()).mult == mult


def test_supernova_adds_the_run_count_of_the_hand_including_this_one():
    _, mult = plain(PAIR)
    counts = {HandType.PAIR: 4}
    assert run(ids("supernova"), PAIR, hand_counts=counts).mult == mult + 4


def test_flower_pot_needs_all_four_suits_among_the_scoring_cards():
    _, mult = plain(FOUR_SUITS_STRAIGHT)
    assert run(ids("flower_pot"), FOUR_SUITS_STRAIGHT).mult == mult * 3
    # Five hearts: a straight flush with only one suit, so no X3.
    all_hearts = ["2H", "3H", "4H", "5H", "6H"]
    _, sf_mult = plain(all_hearts)
    assert run(ids("flower_pot"), all_hearts).mult == sf_mult


def test_seeing_double_needs_a_scoring_club_and_another_suit():
    _, mult = plain(STRAIGHT)
    assert run(ids("seeing_double"), ["2C", "3H", "4D", "5S", "6C"]).mult == mult * 2
    only_clubs = ["2C", "3C", "4C", "5C", "6C"]
    _, sf_mult = plain(only_clubs)
    assert run(ids("seeing_double"), only_clubs).mult == sf_mult


def test_smeared_spade_is_not_another_suit_to_a_club():
    # Under Smeared Joker, Spades and Clubs are one suit: no other suit, so no X2.
    black_only = ["2C", "3S", "4C", "5S", "6C"]
    # Smeared makes this a straight flush; the baseline is the same cards with Smeared alone.
    baseline = run(ids("smeared_joker"), black_only).mult
    assert run(ids("seeing_double", "smeared_joker"), black_only).mult == baseline
