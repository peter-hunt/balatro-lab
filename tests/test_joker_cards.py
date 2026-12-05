"""Per-card jokers (M4 family 3, on each scoring card) and held-in-hand jokers (family 4).

Each test scores a hand with and without the joker, and checks the difference, so the card's own
chips and the hand's base are not part of the expectation."""
from __future__ import annotations

from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import eval_rules_for, initial_hand_levels
from balatro.enums import Rank, Suit
from balatro.hands import contained_hands, evaluate
from balatro.jokers import JokerContext, bind_jokers, make_joker, passive_total
from balatro.scoring import score_hand
from tests.helpers import card

STORE = load_content()
_PASSIVE_CTX = JokerContext(hands_left=0, discards_left=0, ante=1, joker_count=0)


def _as_cards(items):  # type: ignore[no-untyped-def]
    return [item if isinstance(item, Card) else card(item) for item in items]


def run(owned, played, held=(), **ctx_fields):  # type: ignore[no-untyped-def]
    """Score one hand with these owned jokers. `played` and `held` take texts or Card objects."""
    played_cards = _as_cards(played)
    held_cards = _as_cards(held)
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


def delta(owned, played, held=()):  # type: ignore[no-untyped-def]
    """(chips, mult) added by these jokers to this hand, against no jokers."""
    with_jokers = run(owned, played, held)
    plain = run((), played, held)
    return with_jokers.chips - plain.chips, with_jokers.mult - plain.mult


def test_suit_jokers_pay_on_each_card_of_their_suit():
    assert delta(ids("greedy_joker"), ["2D", "2S", "5C"]) == (0, 3)
    assert delta(ids("lusty_joker"), ["2H", "2S", "5C"]) == (0, 3)
    assert delta(ids("wrathful_joker"), ["2S", "2H", "5C"]) == (0, 3)
    assert delta(ids("gluttonous_joker"), ["2C", "2H", "5S"]) == (0, 3)
    assert delta(ids("greedy_joker"), ["2H", "2S", "5C"]) == (0, 0)


def test_arrowhead_and_onyx_agate():
    assert delta(ids("arrowhead"), ["2S", "2H"]) == (50, 0)
    assert delta(ids("onyx_agate"), ["2C", "2H"]) == (0, 7)


def test_wild_card_counts_as_every_suit_for_suit_jokers():
    wild_two = Card(Rank.TWO, Suit.SPADES, enhancement="wild")
    assert delta(ids("greedy_joker"), [wild_two, "2C"]) == (0, 3)


def test_stone_card_counts_as_no_suit():
    stone = Card(Rank.TWO, Suit.DIAMONDS, enhancement="stone")
    assert delta(ids("greedy_joker"), [stone, "2C"]) == (0, 0)


def test_smeared_joker_lets_hearts_pay_the_diamond_joker():
    # Greedy (Diamonds) pays on the Heart too, because Smeared joins red suits.
    assert delta(ids("greedy_joker", "smeared_joker"), ["2H", "2D"]) == (0, 6)


def test_fibonacci_pays_on_ace_two_three_five_eight():
    assert delta(ids("fibonacci"), ["8H", "8S"]) == (0, 16)
    assert delta(ids("fibonacci"), ["4H", "4S"]) == (0, 0)


def test_even_steven_and_odd_todd_split_the_ranks():
    assert delta(ids("even_steven"), ["10H", "10S"]) == (0, 8)
    assert delta(ids("even_steven"), ["7H", "7S"]) == (0, 0)
    assert delta(ids("odd_todd"), ["AH", "AS"]) == (62, 0)
    assert delta(ids("odd_todd"), ["10H", "10S"]) == (0, 0)


def test_scholar_pays_on_aces():
    assert delta(ids("scholar"), ["AH", "AS"]) == (40, 8)
    assert delta(ids("scholar"), ["KH", "KS"]) == (0, 0)


def test_walkie_talkie_pays_on_tens_and_fours():
    assert delta(ids("walkie_talkie"), ["10H", "10S"]) == (20, 8)


def test_face_cards_and_pareidolia():
    assert delta(ids("scary_face"), ["JH", "JS"]) == (60, 0)
    assert delta(ids("smiley_face"), ["KH", "KS"]) == (0, 10)
    assert delta(ids("scary_face"), ["2H", "2S"]) == (0, 0)
    # Pareidolia makes every card a face card, for Scary Face too.
    pareidolia_run = run(ids("scary_face"), ["2H", "2S"], pareidolia=True)
    assert pareidolia_run.chips - run((), ["2H", "2S"]).chips == 60


def test_photograph_is_x2_once_on_the_first_scoring_face_card():
    plain = run((), ["KH", "KS"])
    b = run(ids("photograph"), ["KH", "KS"])
    assert b.mult == plain.mult * 2
    assert [s.source for s in b.steps].count("joker:photograph:card:0") == 1


def test_triboulet_is_x2_on_each_king_and_queen():
    plain = run((), ["KH", "KS"])
    assert run(ids("triboulet"), ["KH", "KS"]).mult == plain.mult * 4
    assert run(ids("triboulet"), ["2H", "2S"]).mult == run((), ["2H", "2S"]).mult


def test_raised_fist_doubles_the_lowest_held_rank_once():
    held = ["9S", "KD", "3H"]
    assert delta(ids("raised_fist"), ["AH", "AS"], held=held) == (0, 6)


def test_raised_fist_ignores_stone_cards_in_hand():
    stone = Card(Rank.TWO, Suit.SPADES, enhancement="stone")
    assert delta(ids("raised_fist"), ["AH", "AS"], held=[stone, "9D"]) == (0, 18)


def test_baron_is_x1_5_per_held_king():
    plain = run((), ["AH", "AS"], held=["KH", "KS", "2C"])
    b = run(ids("baron"), ["AH", "AS"], held=["KH", "KS", "2C"])
    assert b.mult == plain.mult * 1.5 * 1.5


def test_shoot_the_moon_is_plus_13_per_held_queen():
    assert delta(ids("shoot_the_moon"), ["AH", "AS"], held=["QH", "QS", "2C"]) == (0, 26)


def test_blackboard_needs_every_held_card_black_and_counts_an_empty_hand():
    plain = run((), ["2H", "2S"], held=["2S", "KC"])
    assert run(ids("blackboard"), ["2H", "2S"], held=["2S", "KC"]).mult == plain.mult * 3
    red_held = run(ids("blackboard"), ["2H", "2S"], held=["2S", "3H"])
    assert red_held.mult == run((), ["2H", "2S"], held=["2S", "3H"]).mult
    empty = run(ids("blackboard"), ["2H", "2S"], held=[])
    assert empty.mult == run((), ["2H", "2S"], held=[]).mult * 3
