"""Probability jokers (M4 family 10) and the random picks of random_jokers.py: the roll helpers,
Oops! All 6s, seeded replay, and the chance jokers at the engine level."""
from __future__ import annotations

from dataclasses import replace

from balatro.actions import PlayCards
from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import fire_event, new_run, step
from balatro.enums import HandType, Rank, Suit
from balatro.hands import EvalRules, evaluate
from balatro.joker_classes.random_jokers import AncientJoker, TheIdol, hit, next_seed, roll
from balatro.jokers import (
    RANDOM_TAROT,
    JokerContext,
    JokerInstance,
    PassiveMods,
    bind_jokers,
    fire,
    make_joker,
    passive_total,
)
from balatro.rng import RngState
from balatro.scoring import HandLevel, score_hand
from tests.helpers import cards, started_run

STORE = load_content()
TRIALS = 4000


def _ctx(seed: int, *, tag: str = "", doubled: bool = False) -> JokerContext:
    return JokerContext(
        hands_left=3,
        discards_left=3,
        ante=1,
        joker_count=1,
        roll_seed=seed,
        roll_tag=tag,
        odds_doubled=doubled,
    )


def _bound(joker_id: str, slot: int = 0):  # type: ignore[no-untyped-def]
    """The behavior object for one joker, in the given slot, as bind_jokers makes it."""
    behavior = bind_jokers((make_joker(joker_id),), STORE)[0]
    behavior.slot = slot
    return behavior


def _share(predicate, trials: int = TRIALS) -> float:  # type: ignore[no-untyped-def]
    """Share of seeds 0..trials-1 for which predicate(seed) is true."""
    return sum(1 for seed in range(trials) if predicate(seed)) / trials


# --- the roll helpers --------------------------------------------------------------------------


def test_one_in_four_hits_about_a_quarter() -> None:
    joker = _bound("eight_ball")
    share = _share(lambda s: hit(joker, _ctx(s + 1, tag=f"t{s}"), "probe", 4))
    assert 0.22 < share < 0.28


def test_oops_all_6s_doubles_the_chance() -> None:
    joker = _bound("eight_ball")
    share = _share(lambda s: hit(joker, _ctx(s + 1, tag=f"t{s}", doubled=True), "probe", 4))
    assert 0.47 < share < 0.53  # 2 in 4


def test_oops_all_6s_is_a_passive_flag() -> None:
    assert passive_total([_bound("oops_all_6s")], _ctx(1)).odds_doubled is True
    assert passive_total([_bound("eight_ball")], _ctx(1)).odds_doubled is False


def test_a_roll_is_a_pure_function_of_seed_joker_and_tag() -> None:
    joker = _bound("bloodstone")
    first = hit(joker, _ctx(99, tag="p0r0"), "bloodstone", 2)
    assert first == hit(joker, _ctx(99, tag="p0r0"), "bloodstone", 2)


def test_copies_and_slots_roll_separately() -> None:
    first, second = _bound("eight_ball", slot=0), _bound("eight_ball", slot=1)
    differ = sum(
        1
        for seed in range(200)
        if hit(first, _ctx(seed + 1, tag="p0r0"), "eight_ball", 4)
        != hit(second, _ctx(seed + 1, tag="p0r0"), "eight_ball", 4)
    )
    assert differ > 0


def test_a_retrigger_rolls_again() -> None:
    joker = _bound("eight_ball")
    values = {
        roll(joker, _ctx(seed, tag=f"p0r{r}"), "eight_ball", 1000)
        for seed in range(20)
        for r in range(3)
    }
    assert len(values) > 30  # distinct rolls, not one value repeated


def test_misprint_mult_covers_zero_to_twenty_three() -> None:
    joker = _bound("misprint")
    values = [joker.on_independent(_ctx(s, tag="x"), [], []).mult for s in range(TRIALS)]
    assert min(values) == 0
    assert max(values) == 23
    assert all(isinstance(v, int) and 0 <= v <= 23 for v in values)


def test_next_seed_is_a_pure_stream_draw() -> None:
    rng = RngState.from_seed(7)
    seed_a, after_a = next_seed(rng, ante=1)
    seed_b, _ = next_seed(rng, ante=1)
    assert seed_a == seed_b  # the same state gives the same draw
    assert after_a.counters != rng.counters  # the state moved on
    seed_c, _ = next_seed(after_a, ante=1)
    assert seed_c != seed_a  # the next group gets a new seed
    other_ante, _ = next_seed(rng, ante=2)
    assert other_ante != seed_a  # each ante has its own stream


# --- joker effects, unit level -----------------------------------------------------------------


def test_gros_michel_is_destroyed_at_round_end_about_one_time_in_six() -> None:
    instances = (make_joker("gros_michel"),)

    def destroyed(seed: int, doubled: bool = False) -> bool:
        ctx = _ctx(seed, doubled=doubled)
        return not fire(instances, STORE, lambda j: j.on_round_end(ctx)).jokers

    assert 0.14 < _share(destroyed) < 0.19
    assert 0.31 < _share(lambda s: destroyed(s, doubled=True)) < 0.36  # 2 in 6


def test_cavendish_is_rarely_destroyed_and_always_gives_x3() -> None:
    joker = _bound("cavendish")
    assert joker.on_independent(_ctx(1), [], []).x_mult == 3.0
    destroyed = sum(1 for s in range(TRIALS) if joker.on_round_end(_ctx(s)) is not None)
    assert destroyed < 15  # about 4 in 4000


def test_a_copy_of_gros_michel_never_rolls_at_round_end() -> None:
    copy = type(_bound("gros_michel"))(JokerInstance(id="gros_michel"), is_copy=True)
    assert all(copy.on_round_end(_ctx(s)) is None for s in range(200))


def test_eight_ball_only_rolls_for_eights() -> None:
    joker = _bound("eight_ball")
    eight = Card(Rank.EIGHT, Suit.HEARTS)
    nine = Card(Rank.NINE, Suit.HEARTS)
    share = _share(lambda s: joker.on_card_scored(_ctx(s, tag="p0r0"), eight, [eight]) is not None)
    assert 0.22 < share < 0.28
    assert all(joker.on_card_scored(_ctx(s, tag="p0r0"), nine, [nine]) is None for s in range(200))


def test_bloodstone_only_hearts_and_wild_cards_count() -> None:
    joker = _bound("bloodstone")
    spade = Card(Rank.KING, Suit.SPADES)
    heart = Card(Rank.KING, Suit.HEARTS)
    wild = Card(Rank.KING, Suit.SPADES, enhancement="wild")
    assert all(joker.on_card_scored(_ctx(s), spade, [spade]) is None for s in range(100))
    share_heart = _share(lambda s: joker.on_card_scored(_ctx(s), heart, [heart]) is not None)
    share_wild = _share(lambda s: joker.on_card_scored(_ctx(s), wild, [wild]) is not None)
    assert 0.47 < share_heart < 0.53
    assert 0.47 < share_wild < 0.53


def test_business_card_pays_two_dollars_on_face_cards_only() -> None:
    joker = _bound("business_card")
    seven = Card(Rank.SEVEN, Suit.CLUBS)
    king = Card(Rank.KING, Suit.CLUBS)
    assert all(joker.on_card_scored(_ctx(s), seven, [seven]) is None for s in range(100))
    paid = [joker.on_card_scored(_ctx(s), king, [king]) for s in range(TRIALS)]
    money = [e.money for e in paid if e is not None]
    assert set(money) == {2}
    assert 0.47 < len(money) / TRIALS < 0.53


def test_reserved_parking_pays_one_dollar_per_face_card_held() -> None:
    joker = _bound("reserved_parking")
    seven = Card(Rank.SEVEN, Suit.CLUBS)
    king = Card(Rank.KING, Suit.CLUBS)
    assert all(joker.on_card_held(_ctx(s), seven) is None for s in range(100))
    paid = [joker.on_card_held(_ctx(s), king) for s in range(TRIALS)]
    assert {e.money for e in paid if e is not None} == {1}
    assert 0.47 < sum(1 for e in paid if e is not None) / TRIALS < 0.53


def test_space_joker_levels_the_hand_about_one_time_in_four() -> None:
    joker = _bound("space_joker")
    ups = [joker.upgrades_played_hand(_ctx(s)) for s in range(TRIALS)]
    assert set(ups) == {0, 1}
    assert 0.22 < sum(ups) / TRIALS < 0.28


def test_hallucination_asks_for_a_random_tarot_half_the_time() -> None:
    joker = _bound("hallucination")
    effects = [joker.on_pack_opened(_ctx(s)) for s in range(TRIALS)]
    created = [e for e in effects if e is not None]
    assert 0.47 < len(created) / TRIALS < 0.53
    assert all(e.create_consumables == (RANDOM_TAROT,) for e in created)


def test_ancient_joker_suit_is_chosen_at_start_and_changes_each_round() -> None:
    first_ctx = _ctx(5)
    state = fire(
        (make_joker("ancient_joker"),), STORE, lambda j: j.on_blind_select(first_ctx)
    ).jokers
    counter = state[0].counter
    assert counter != 0
    for seed in range(50):
        round_end = _ctx(seed)
        state = fire(state, STORE, lambda j, c=round_end: j.on_round_end(c)).jokers
        assert state[0].counter != counter  # a new suit each round, never the same one
        counter = state[0].counter


def test_ancient_joker_scores_x15_on_its_suit_and_wild_cards() -> None:
    code = list(Suit).index(Suit.HEARTS) + 1
    joker = AncientJoker(JokerInstance(id="ancient_joker", counter=code), {})
    heart = Card(Rank.TWO, Suit.HEARTS)
    spade = Card(Rank.TWO, Suit.SPADES)
    wild = Card(Rank.TWO, Suit.SPADES, enhancement="wild")
    assert joker.on_card_scored(_ctx(1), heart, []).x_mult == 1.5
    assert joker.on_card_scored(_ctx(1), spade, []) is None
    assert joker.on_card_scored(_ctx(1), wild, []).x_mult == 1.5


def test_the_idol_targets_one_card_of_the_deck_and_scores_x2() -> None:
    king = Card(Rank.KING, Suit.HEARTS)
    two = Card(Rank.TWO, Suit.CLUBS)
    deck = (king, two)
    fresh = TheIdol(JokerInstance(id="the_idol"), {})
    chosen = fresh.on_round_end(replace(_ctx(3), full_deck=deck))
    assert chosen is not None
    idol = TheIdol(JokerInstance(id="the_idol", counter=chosen.counter), {})
    scored = [c for c in deck if idol.on_card_scored(_ctx(1), c, []) is not None]
    assert len(scored) == 1
    assert idol.on_card_scored(_ctx(1), scored[0], []).x_mult == 2.0


def test_credit_card_and_showman_are_passive_flags() -> None:
    mods = passive_total([_bound("credit_card"), _bound("showman")], _ctx(1))
    assert mods.credit_cards == 1
    assert mods.showman is True
    assert mods.odds_doubled is False
    assert PassiveMods() == PassiveMods(credit_cards=0)


# --- the engine: a seed replays the same outcome ------------------------------------------------

EIGHTS = cards("8H", "2C", "3C", "4C", "5C", "6C", "9C", "10C")


def _play_with(seed: int, joker_ids: tuple[str, ...], hand: list[Card], play: tuple[int, ...]):  # type: ignore[no-untyped-def]
    """Start a run, give it these jokers and this hand, and play the given indices."""
    state = started_run(seed, STORE)
    state = replace(state, jokers=tuple(make_joker(j) for j in joker_ids))
    assert state.round is not None
    state = replace(state, round=replace(state.round, hand=tuple(hand)))
    return step(state, STORE, PlayCards(play)).state


def test_a_seed_replays_the_same_outcome() -> None:
    ids = ("eight_ball", "space_joker", "bloodstone")
    first = _play_with(11, ids, EIGHTS, (0, 1))
    again = _play_with(11, ids, EIGHTS, (0, 1))
    assert first == again  # tarots, levels, cards and the RNG counters all match


def test_eight_ball_creates_tarots_only_some_of_the_time() -> None:
    made = 0
    for seed in range(40):
        state = _play_with(seed, ("eight_ball",), EIGHTS, (0,))
        assert all(item in STORE.tarots for item in state.consumables)
        made += len(state.consumables)
    assert 1 <= made <= 39


def test_space_joker_changes_the_played_hand_level_before_scoring() -> None:
    pair = cards("8H", "8C", "3C", "4C", "5C", "6C", "9C", "10C")
    levels = {_play_with(s, ("space_joker",), pair, (0, 1)).hand_levels[HandType.PAIR].level
              for s in range(40)}
    assert levels == {1, 2}


def test_hallucination_opening_a_pack_draws_from_the_effect_stream() -> None:
    made = 0
    for seed in range(40):
        state = replace(new_run(seed, STORE), jokers=(make_joker("hallucination"),))
        after = fire_event(state, STORE, lambda j, c: j.on_pack_opened(c))
        assert after.rng.counters != state.rng.counters  # the roll drew from the stream
        made += len(after.consumables)
    assert 1 <= made <= 39


def test_each_hook_group_takes_one_seed_from_the_effect_stream() -> None:
    state = replace(new_run(2, STORE), jokers=(make_joker("hallucination"),))
    once = fire_event(state, STORE, lambda j, c: None)
    assert once.rng.counters.get("effect/ante=1") == 1


def test_score_hand_reports_created_tarots_in_the_breakdown() -> None:
    eight = Card(Rank.EIGHT, Suit.HEARTS)
    hand = evaluate((eight,), EvalRules())
    jokers = bind_jokers((make_joker("eight_ball"),), STORE)
    levels = {HandType.HIGH_CARD: HandLevel(level=1, chips=5, mult=1)}
    base = JokerContext(hands_left=3, discards_left=3, ante=1, joker_count=1)
    made = 0
    for seed in range(40):
        breakdown = score_hand(
            (eight,), hand, levels, jokers, replace(base, roll_seed=seed), STORE
        )
        made += len(breakdown.created_consumables)
        assert breakdown.card_changes == ()
    assert 1 <= made <= 39
