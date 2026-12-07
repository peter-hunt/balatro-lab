"""Scaling-state jokers (roadmap M4 families 7 and 8): the hook rules, plus the engine paths the
state depends on (blind select, round end, sale, the loss path for Mr. Bones)."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro.actions import SelectBlind
from balatro.content.loader import load_content
from balatro.engine import (
    StepResult,
    _finish_round,
    _sell_joker,
    _settle,
    apply_fire,
    new_run,
    step,
)
from balatro.enums import HandType, Phase
from balatro.joker_classes import destruction_jokers, scaling_jokers
from balatro.jokers import (
    JOKER_CLASSES,
    Effect,
    FireResult,
    JokerBase,
    JokerContext,
    JokerInstance,
    make_joker,
    sell_values,
)
from balatro.state import RoundState
from tests.helpers import card, cards, started_run

STORE = load_content()


def ctx(**kwargs) -> JokerContext:
    base = {"hands_left": 3, "discards_left": 2, "ante": 1, "joker_count": 1}
    base.update(kwargs)
    return JokerContext(**base)


def joker(joker_id: str, counter: int = 0, **kwargs) -> JokerBase:
    """A behavior object for a joker with this state, outside an engine run."""
    return JOKER_CLASSES[joker_id](JokerInstance(id=joker_id, counter=counter, **kwargs), {})


def with_jokers(state, *jokers):
    return replace(state, jokers=tuple(jokers))


def ids(state) -> list[str]:
    return [j.id for j in state.jokers]


# --- registration --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "joker_id",
    [
        "invisible_joker", "ride_the_bus", "green_joker", "hologram", "vampire", "obelisk",
        "lucky_cat", "campfire", "ramen", "ice_cream", "red_card", "flash_card", "constellation",
        "fortune_teller", "hit_the_road", "glass_joker", "steel_joker", "stone_joker",
        "throwback", "castle", "bull", "blue_joker", "erosion", "popcorn", "swashbuckler",
        "wee_joker", "runner", "square_joker", "spare_trousers", "madness", "ceremonial_dagger",
        "riff_raff", "burglar", "vagabond", "sixth_sense", "seance", "superposition", "mr_bones",
    ],
)
def test_each_joker_in_scope_is_registered_with_its_yaml_id(joker_id):
    assert joker_id in JOKER_CLASSES
    assert joker_id in STORE.jokers
    assert JOKER_CLASSES[joker_id].id == joker_id


def test_pools_hold_only_implemented_consumables_and_common_jokers():
    from balatro import consumables

    for spectral in destruction_jokers.SPECTRAL_POOL:
        assert consumables.implemented(STORE, spectral), spectral
    for common in destruction_jokers.COMMON_JOKERS:
        assert STORE.jokers[common].rarity == "common", common


# --- family 8: scaling state, hook rules ---------------------------------------------------


def test_ride_the_bus_gains_without_a_scoring_face_and_resets_on_one():
    j = joker("ride_the_bus", counter=2)
    assert j.on_hand_played(ctx(), cards("2S", "5H"), cards("2S", "5H")) == Effect(counter=1)
    assert j.on_hand_played(ctx(), cards("KS"), cards("KS")) == Effect(reset=True)
    assert j.on_independent(ctx(), [], []) == Effect(mult=2)


def test_green_joker_gains_per_hand_and_floors_at_zero_on_discards():
    j = joker("green_joker", counter=0)
    assert j.on_discard(ctx(), cards("2S")) is None  # nothing to lose at zero
    assert j.on_hand_played(ctx(), [], []) == Effect(counter=1)
    assert joker("green_joker", counter=3).on_discard(ctx(), cards("2S")) == Effect(counter=-1)
    assert joker("green_joker", counter=0).on_independent(ctx(), [], []) == Effect(mult=0)


def test_hologram_gains_for_each_card_added_to_the_deck():
    assert joker("hologram").on_cards_added(ctx(), 2) == Effect(counter=2)
    assert joker("hologram", counter=4).on_independent(ctx(), [], []) == Effect(x_mult=2.0)


def test_vampire_gains_for_each_enhanced_scoring_card_only_and_strips_them():
    j = joker("vampire")
    enhanced = card("KS", enhancement="steel")
    assert j.on_hand_played(ctx(), [enhanced], [enhanced]) == Effect(
        counter=1, strip_enhancements=True
    )
    assert j.on_hand_played(ctx(), [card("KS")], [card("KS")]) is None


def test_obelisk_resets_on_the_most_played_hand_and_gains_otherwise():
    j = joker("obelisk", counter=1)
    # Pair played 3 times is the most played; this hand is a pair, so it resets.
    most = ctx(hand_type=HandType.PAIR, hand_counts={HandType.PAIR: 3, HandType.FLUSH: 1})
    assert j.on_hand_played(most, [], []) == Effect(reset=True)
    # Flush is not the most played, so it gains.
    other = ctx(hand_type=HandType.FLUSH, hand_counts={HandType.PAIR: 3, HandType.FLUSH: 1})
    assert j.on_hand_played(other, [], []) == Effect(counter=1)
    # The first hand of a run is not the most played (no most played hand yet).
    first = ctx(hand_type=HandType.PAIR, hand_counts={HandType.PAIR: 1})
    assert joker("obelisk").on_hand_played(first, [], []) == Effect(counter=1)
    assert joker("obelisk", counter=5).on_independent(ctx(), [], []).x_mult == pytest.approx(2.0)


def test_lucky_cat_grows_on_each_lucky_trigger():
    assert joker("lucky_cat").on_lucky_trigger(ctx(), card("KS", enhancement="lucky")) == Effect(
        counter=1
    )
    assert joker("lucky_cat", counter=4).on_independent(ctx(), [], []) == Effect(x_mult=2.0)


def test_campfire_gains_per_sale_and_resets_on_a_boss():
    j = joker("campfire", counter=3)
    assert j.on_sell(ctx(), "joker") == Effect(counter=1)
    assert j.on_sell(ctx(), "consumable") == Effect(counter=1)
    assert j.on_boss_defeated(ctx()) == Effect(reset=True)
    assert joker("campfire", counter=4).on_independent(ctx(), [], []) == Effect(x_mult=2.0)


def test_ramen_loses_per_discarded_card_floors_at_x1_and_destroys_after_100():
    assert joker("ramen").on_discard(ctx(), []) is None
    assert joker("ramen").on_discard(ctx(), cards("2S", "3S")) == Effect(
        counter=2, destroy_self=False
    )
    assert joker("ramen", counter=98).on_discard(ctx(), cards("2S", "3S")) == Effect(
        counter=2, destroy_self=True
    )
    assert joker("ramen", counter=50).on_independent(ctx(), [], []).x_mult == pytest.approx(1.5)
    assert joker("ramen", counter=150).on_independent(ctx(), [], []).x_mult == 1.0


def test_ice_cream_loses_chips_per_hand_and_destroys_at_zero():
    j = joker("ice_cream")
    assert j.on_hand_played(ctx(), [], []) == Effect(counter=-5)
    assert joker("ice_cream", counter=-100).on_hand_resolved(ctx(), []) == Effect(
        destroy_self=True
    )
    assert joker("ice_cream", counter=-95).on_hand_resolved(ctx(), []) == Effect(
        destroy_self=False
    )
    assert joker("ice_cream", counter=-40).on_independent(ctx(), [], []) == Effect(chips=60)


def test_red_card_and_flash_card_gain_mult_on_skips_and_rerolls():
    assert joker("red_card").on_pack_skipped(ctx()) == Effect(counter=3)
    assert joker("flash_card").on_reroll(ctx()) == Effect(counter=2)
    assert joker("red_card", counter=6).on_independent(ctx(), [], []) == Effect(mult=6)


def test_constellation_and_fortune_teller_count_only_their_consumable_kind():
    assert joker("constellation").on_consumable_used(ctx(), "planet") == Effect(counter=1)
    assert joker("constellation").on_consumable_used(ctx(), "tarot") is None
    assert joker("fortune_teller").on_consumable_used(ctx(), "tarot") == Effect(counter=1)
    assert joker("fortune_teller").on_consumable_used(ctx(), "planet") is None


def test_hit_the_road_counts_jacks_and_resets_each_round():
    j = joker("hit_the_road")
    assert j.on_discard(ctx(), cards("JS", "JH", "2C")) == Effect(counter=2)
    assert j.on_discard(ctx(), cards("2C")) is None
    assert j.on_round_end(ctx()) == Effect(reset=True)
    assert joker("hit_the_road", counter=2).on_independent(ctx(), [], []) == Effect(x_mult=2.0)


def test_glass_joker_counts_broken_glass_cards():
    j = joker("glass_joker")
    assert j.on_card_destroyed(ctx(), card("KS", enhancement="glass")) == Effect(counter=1)
    assert j.on_card_destroyed(ctx(), card("KS")) is None


def test_steel_and_stone_jokers_count_the_full_deck():
    deck = (
        card("KS", enhancement="steel"),
        card("2H", enhancement="steel"),
        card("3C", enhancement="stone"),
        card("4D"),
    )
    assert joker("steel_joker").on_independent(ctx(full_deck=deck), [], []).x_mult == (
        pytest.approx(1.4)
    )
    assert joker("stone_joker").on_independent(ctx(full_deck=deck), [], []) == Effect(chips=25)


def test_throwback_counts_blinds_skipped_this_run():
    assert joker("throwback").on_independent(ctx(blinds_skipped=2), [], []) == Effect(
        x_mult=1.5
    )


def test_castle_counts_the_deck_majority_suit_and_adds_chips():
    deck = cards("2H", "3H", "4H", "5S")
    j = joker("castle")
    assert j.on_discard(ctx(full_deck=tuple(deck)), cards("9H", "9S")) == Effect(counter=3)
    assert joker("castle", counter=9).on_independent(ctx(), [], []) == Effect(chips=9)


def test_bull_blue_erosion_and_popcorn_read_money_deck_and_rounds():
    assert joker("bull").on_independent(ctx(money=7), [], []) == Effect(chips=14)
    assert joker("blue_joker").on_independent(ctx(deck_remaining=30), [], []) == Effect(chips=60)
    full = tuple(cards(*["2S"] * 50))
    assert joker("erosion").on_independent(ctx(full_deck=full), [], []) == Effect(mult=8)
    assert joker("popcorn", counter=-4).on_independent(ctx(), [], []) == Effect(mult=16)
    assert joker("popcorn").on_round_end(ctx()) == Effect(counter=-4, destroy_self=False)
    assert joker("popcorn", counter=-16).on_round_end(ctx()) == Effect(
        counter=-4, destroy_self=True
    )


def test_swashbuckler_adds_the_other_jokers_sell_values():
    own = JokerInstance(id="swashbuckler")
    j = JOKER_CLASSES["swashbuckler"](own, {})
    j_ctx = ctx(
        jokers=(own, JokerInstance(id="joker"), JokerInstance(id="bull")),
        sell_values=(2, 3, 4),
    )
    assert j.on_independent(j_ctx, [], []) == Effect(mult=7)  # the other two: 3 + 4


def test_wee_square_runner_and_spare_trousers_gain_on_their_triggers():
    assert joker("wee_joker").on_card_scored(ctx(), card("2S"), []) == Effect(counter=1)
    assert joker("wee_joker").on_card_scored(ctx(), card("3S"), []) is None
    assert joker("wee_joker", counter=2).on_independent(ctx(), [], []) == Effect(chips=16)
    straight = ctx(contained=frozenset({HandType.STRAIGHT}))
    assert joker("runner").on_hand_played(straight, [], []) == Effect(counter=15)
    assert joker("runner").on_hand_played(ctx(), [], []) is None
    assert joker("square_joker").on_hand_played(ctx(), cards(*["2S", "3S", "4S", "5S"]), []) == (
        Effect(counter=4)
    )
    assert joker("square_joker").on_hand_played(ctx(), cards("2S"), []) is None
    two_pair = ctx(contained=frozenset({HandType.TWO_PAIR}))
    assert joker("spare_trousers").on_hand_played(two_pair, [], []) == Effect(counter=2)


# --- family 7: Invisible Joker ---------------------------------------------------------------


def test_invisible_joker_counts_rounds_up_to_two():
    j = joker("invisible_joker")
    assert j.on_round_end(ctx()) == Effect(counter=1)
    assert joker("invisible_joker", counter=2).on_round_end(ctx()) is None


def test_selling_invisible_joker_after_two_rounds_duplicates_a_joker_without_negative():
    state = new_run(7, STORE)
    state = with_jokers(
        state,
        make_joker("invisible_joker"),
        make_joker("joker", edition="negative"),
    )
    state = replace(
        state,
        phase=Phase.SHOP,
        jokers=(replace(state.jokers[0], counter=2), state.jokers[1]),
    )
    out = _sell_joker(state, STORE, _sell(0)).state
    assert ids(out) == ["joker", "joker"]
    assert out.jokers[0].edition == "negative"  # the source keeps its own edition
    assert out.jokers[1].edition == "base"  # the copy drops Negative


def test_selling_invisible_joker_before_two_rounds_duplicates_nothing():
    state = with_jokers(new_run(7, STORE), make_joker("invisible_joker"), make_joker("joker"))
    out = _sell_joker(state, STORE, _sell(0)).state
    assert ids(out) == ["joker"]


def test_a_duplicate_of_invisible_joker_starts_its_counter_at_zero():
    sold = JokerInstance(id="invisible_joker", counter=2)
    post_sale = replace(new_run(7, STORE), jokers=(JokerInstance(id="invisible_joker", counter=2),))
    out = scaling_jokers.duplicate_on_sell(post_sale, STORE, sold)
    assert ids(out) == ["invisible_joker", "invisible_joker"]
    assert out.jokers[1].counter == 0


# --- family 9 (copy-free parts): Burglar, Vagabond, Mr. Bones --------------------------------


def test_burglar_adds_three_hands_and_loses_all_discards_on_blind_select():
    state = with_jokers(new_run(42, STORE), make_joker("burglar"))
    out = step(state, STORE, SelectBlind()).state
    assert out.round is not None
    assert out.round.hands_left == state.rules.hands_per_round + 3
    assert out.round.discards_left == 0


def test_mr_bones_saves_a_lost_round_at_a_quarter_of_the_target_and_self_destructs():
    state = started_run(42, STORE)
    target = state.round.blind.target_chips
    assert state.round is not None
    state = with_jokers(state, make_joker("mr_bones"), make_joker("joker"))
    lost = replace(
        state,
        round=replace(state.round, hands_left=0, chips_scored=target // 4 + 1),
    )
    out = _settle(StepResult(lost, 0.0, False, {}), STORE).state
    assert out.phase is not Phase.LOST
    assert "mr_bones" not in ids(out)


def test_mr_bones_does_nothing_below_a_quarter_of_the_target():
    state = started_run(42, STORE)
    assert state.round is not None
    state = with_jokers(state, make_joker("mr_bones"))
    lost = replace(state, round=replace(state.round, hands_left=0, chips_scored=0))
    out = _settle(StepResult(lost, 0.0, False, {}), STORE).state
    assert out.phase is Phase.LOST
    assert ids(out) == ["mr_bones"]


# --- helpers for the engine tests in this file -----------------------------------------------


def _sell(slot: int):
    from balatro.actions import SellJoker

    return SellJoker(slot=slot)


def test_fire_result_added_cards_reach_hologram_through_apply_fire():
    state = with_jokers(new_run(7, STORE), make_joker("hologram"))
    result = FireResult(
        jokers=state.jokers,
        money=0,
        entries=(),
        added_cards=(card("AS"), card("KS")),
    )
    out = apply_fire(state, STORE, result)
    assert out.jokers[0].counter == 2
    assert len(out.deck_cards) == len(state.deck_cards) + 2


def test_sell_values_of_scaling_jokers_are_their_half_cost_plus_bonus():
    state = with_jokers(new_run(7, STORE), make_joker("madness"))
    assert sell_values(state.jokers, STORE)[0] == (STORE.jokers["madness"].cost or 0) // 2


def test_round_end_resets_hit_the_road_and_ticks_invisible_joker_through_finish_round():
    state = started_run(42, STORE)
    state = with_jokers(
        state,
        replace(make_joker("hit_the_road"), counter=4),
        make_joker("invisible_joker"),
    )
    assert isinstance(state.round, RoundState)
    out, _ = _finish_round(state, STORE, won=True)
    by_id = {j.id: j for j in out.jokers}
    assert by_id["hit_the_road"].counter == 0
    assert by_id["invisible_joker"].counter == 1


def test_erosion_counts_below_the_decks_own_starting_size() -> None:
    full = tuple(card("AS") for _ in range(37))
    assert joker("erosion").on_independent(
        ctx(full_deck=full, deck_start_size=40), [], []
    ) == Effect(mult=12)


def test_glass_joker_misses_glass_destroyed_by_a_spectral_card():
    glass = replace(card("KS"), enhancement="glass")
    j = joker("glass_joker")
    assert j.on_card_destroyed(ctx(), glass) == Effect(counter=1)
    assert j.on_card_destroyed(ctx(destroyed_by_spectral=True), glass) is None
