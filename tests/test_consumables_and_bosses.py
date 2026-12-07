"""Tarot, spectral and boss rules (M1 and M2 in docs/roadmap.md). Each test builds a small state
by hand, so the expected cards are fixed rather than drawn from a seed."""
from __future__ import annotations

from dataclasses import replace

from balatro import bosses
from balatro.actions import PlayCards, UseConsumable
from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import legal_actions, step
from balatro.enums import HandType, Rank, Suit
from balatro.jokers import make_joker
from balatro.scoring import HandLevel
from tests.helpers import card, started_run

STORE = load_content()


def with_hand(state, texts: list[str], boss: str | None = None, consumables_=()):
    """A playing state whose hand is exactly `texts`, with the run's deck kept in step."""
    hand = tuple(card(t) for t in texts)
    rnd = state.round
    assert rnd is not None
    blind = replace(rnd.blind, boss_id=boss)
    rnd = replace(rnd, hand=hand, blind=blind, hand_size=len(hand))
    return replace(state, round=rnd, consumables=tuple(consumables_))


def playing(seed: int = 42, texts=("AH", "KH", "QH", "JH", "10H", "2C", "3C", "4C")):
    state = started_run(seed, STORE)
    return with_hand(state, list(texts))


def use(state, slot: int, targets: tuple[int, ...] = ()):
    return step(state, STORE, UseConsumable(slot, targets)).state


# --- planets and the Fool ----------------------------------------------------------------


def test_black_hole_levels_every_hand_up_one():
    state = replace(playing(), consumables=("black_hole",))
    before = state.hand_levels[HandType.PAIR]
    after = use(state, 0)
    assert after.hand_levels[HandType.PAIR].level == before.level + 1
    assert all(after.hand_levels[h].level == 2 for h in HandType)


def test_fool_recreates_the_last_tarot_and_is_not_legal_without_one():
    state = playing()
    fool_only = replace(state, consumables=("the_fool",))
    assert UseConsumable(0) not in legal_actions(fool_only, STORE)
    with_last = replace(fool_only, last_tarot_or_planet="the_hermit")
    after = use(with_last, 0)
    assert after.consumables == ("the_hermit",)
    assert after.last_tarot_or_planet == "the_hermit"  # the Fool does not replace it


def test_creation_needs_a_free_slot():
    state = replace(playing(), consumables=("the_high_priestess", "the_emperor"))
    full = state.rules.consumable_slots
    assert full == 2
    after = use(state, 0)  # frees its own slot, so one planet fits (two slots, one left)
    assert len(after.consumables) == 2
    assert after.consumables[0] == "the_emperor"
    assert full == 2


# --- money ---------------------------------------------------------------------------------


def test_hermit_doubles_money_up_to_twenty():
    poor = replace(playing(), consumables=("the_hermit",), money=10)
    assert use(poor, 0).money == 20
    rich = replace(playing(), consumables=("the_hermit",), money=50)
    assert use(rich, 0).money == 70


# --- hand-card tarots ------------------------------------------------------------------------


def test_empress_enhances_two_cards_and_the_run_deck_keeps_it():
    state = with_hand(started_run(42, STORE), ["AH", "KH", "QH"], consumables_=("the_empress",))
    after = use(state, 0, (0, 1))
    assert [c.enhancement for c in after.round.hand] == ["mult", "mult", None]
    assert Card(Rank.ACE, Suit.HEARTS, enhancement="mult") in after.deck_cards
    assert after.last_tarot_or_planet == "the_empress"


def test_the_two_card_enhancers_take_one_or_two_cards_but_death_takes_exactly_two():
    # design.md 17, R11: the pages say "2 selected cards" and are silent on fewer
    for tarot, enhancement in (
        ("the_magician", "lucky"),
        ("the_empress", "mult"),
        ("the_hierophant", "bonus"),
    ):
        state = with_hand(started_run(42, STORE), ["AH", "KH", "QH"], consumables_=(tarot,))
        assert UseConsumable(0, ()) not in legal_actions(state, STORE)
        assert UseConsumable(0, (0, 1, 2)) not in legal_actions(state, STORE)
        after = use(state, 0, (1,))
        assert [c.enhancement for c in after.round.hand] == [None, enhancement, None]
    state = with_hand(started_run(42, STORE), ["AH", "KH", "QH"], consumables_=("death",))
    assert UseConsumable(0, (0,)) not in legal_actions(state, STORE)
    assert UseConsumable(0, (0, 1)) in legal_actions(state, STORE)


def test_strength_wraps_an_ace_to_a_two_and_up_to_means_one_or_more():
    state = with_hand(started_run(42, STORE), ["AS", "5D"], consumables_=("strength",))
    assert UseConsumable(0, ()) not in legal_actions(state, STORE)  # up to 2: at least one
    after = use(state, 0, (0,))
    assert after.round.hand[0].rank is Rank.TWO
    assert after.round.hand[1].rank is Rank.FIVE


def test_star_converts_up_to_three_cards_to_diamonds():
    state = with_hand(started_run(42, STORE), ["2S", "3S", "4S"], consumables_=("the_star",))
    after = use(state, 0, (0, 2))
    assert [c.suit for c in after.round.hand] == [Suit.DIAMONDS, Suit.SPADES, Suit.DIAMONDS]


def test_death_turns_the_left_card_into_a_copy_of_the_right():
    state = with_hand(started_run(42, STORE), ["2S", "KH"], consumables_=("death",))
    after = use(state, 0, (0, 1))
    left = after.round.hand[0]
    assert (left.rank, left.suit) == (Rank.KING, Suit.HEARTS)
    assert after.round.hand[1] == card("KH")


def test_hanged_man_removes_cards_from_the_run_for_good():
    state = with_hand(started_run(42, STORE), ["AH", "KH", "QH"], consumables_=("the_hanged_man",))
    before = len(state.deck_cards)
    after = use(state, 0, (0, 1))
    assert len(after.round.hand) == 1
    assert len(after.deck_cards) == before - 2


def test_enhancement_and_seal_and_edition_tarots_on_one_card():
    state = with_hand(started_run(42, STORE), ["AH", "KH"], consumables_=("the_devil",))
    assert use(state, 0, (1,)).round.hand[1].enhancement == "gold"
    talisman = with_hand(started_run(42, STORE), ["AH"], consumables_=("talisman",))
    assert use(talisman, 0, (0,)).round.hand[0].seal == "gold"


# --- spectral: hand-wide and random ----------------------------------------------------------


def test_immolate_needs_five_cards_and_pays_twenty():
    four = with_hand(started_run(42, STORE), ["AH", "KH", "QH", "JH"], consumables_=("immolate",))
    assert UseConsumable(0) not in legal_actions(four, STORE)
    five = with_hand(
        started_run(42, STORE), ["AH", "KH", "QH", "JH", "10H"], consumables_=("immolate",)
    )
    after = use(five, 0)
    assert after.money == five.money + 20
    assert after.round.hand == ()


def test_familiar_destroys_one_and_adds_three_enhanced_faces():
    state = with_hand(started_run(42, STORE), ["2C", "3C"], consumables_=("familiar",))
    after = use(state, 0)
    assert len(after.round.hand) == 2 - 1 + 3
    added = after.round.hand[-3:]
    assert all(c.rank in (Rank.JACK, Rank.QUEEN, Rank.KING) and c.enhancement for c in added)


def test_sigil_makes_the_hand_one_suit_and_ouija_costs_a_hand_size():
    state = with_hand(started_run(42, STORE), ["2C", "3D", "4H"], consumables_=("sigil",))
    after = use(state, 0)
    assert len({c.suit for c in after.round.hand}) == 1
    ouija = with_hand(started_run(42, STORE), ["2C", "3D"], consumables_=("ouija",))
    after = use(ouija, 0)
    assert len({c.rank for c in after.round.hand}) == 1
    assert after.rules.hand_size == ouija.rules.hand_size - 1


def test_talisman_and_cryptid_need_a_selected_card():
    state = with_hand(started_run(42, STORE), ["7S"], consumables_=("cryptid",))
    after = use(state, 0, (0,))
    assert [c.rank for c in after.round.hand] == [Rank.SEVEN] * 3
    assert UseConsumable(0, ()) not in legal_actions(state, STORE)


def test_judgement_needs_a_free_joker_slot():
    from balatro.jokers import make_joker

    base = replace(playing(), consumables=("judgement",))
    assert any(isinstance(a, UseConsumable) for a in legal_actions(base, STORE))
    full = replace(base, jokers=tuple(make_joker("joker") for _ in range(base.rules.joker_slots)))
    assert not any(isinstance(a, UseConsumable) for a in legal_actions(full, STORE))


def test_planets_are_usable_in_the_shop_but_hand_tarots_are_not():
    from balatro.enums import Phase

    shopping = replace(
        playing(), phase=Phase.SHOP, round=None, consumables=("mercury", "the_empress")
    )
    usable = [a for a in legal_actions(shopping, STORE) if isinstance(a, UseConsumable)]
    assert usable == [UseConsumable(0, ())]


# --- bosses --------------------------------------------------------------------------------


def boss_state(boss: str, texts=("AH", "KH", "QH", "JH", "10H", "2C")):
    return with_hand(started_run(42, STORE), list(texts), boss=boss)


def test_psychic_void_plays_score_nothing_but_use_the_hand():
    state = boss_state("the_psychic")  # six cards in hand
    four = PlayCards((0, 1, 2, 3))
    assert four in legal_actions(state, STORE)  # allowed, but void
    after = step(state, STORE, four).state
    assert after.round.chips_scored == 0
    assert after.round.hands_left == state.round.hands_left - 1
    five = step(state, STORE, PlayCards((0, 1, 2, 3, 4)))
    assert five.info["void"] is False
    assert five.info["score"] > 0


def test_void_plays_are_never_missing_so_the_round_cannot_stall():
    state = boss_state("the_mouth")
    state = replace(state, round=replace(state.round, hand_types=(HandType.PAIR,)))
    assert any(isinstance(a, PlayCards) for a in legal_actions(state, STORE))


def test_club_plant_and_pillar_debuff_on_draw():
    state = boss_state("the_club")
    dealt, _ = bosses.deal(state, state.round.hand, first_hand=False, after_play=False)
    assert [c.debuffed for c in dealt] == [False, False, False, False, False, True]
    plant = boss_state("the_plant")
    dealt, _ = bosses.deal(plant, plant.round.hand, first_hand=False, after_play=False)
    assert [c.debuffed for c in dealt] == [False, True, True, True, False, False]  # K, Q, J


def test_pillar_debuffs_cards_played_earlier_in_the_ante():
    state = boss_state("the_pillar")
    played = bosses.record_played(state, (card("AH"),), HandType.HIGH_CARD)
    dealt, _ = bosses.deal(played, (card("AH"), card("2C")), first_hand=False, after_play=False)
    assert [c.debuffed for c in dealt] == [True, False]


def test_needle_and_water_set_hands_and_discards():
    needle = boss_state("the_needle")
    assert bosses.start_round(needle, STORE).round.hands_left == 1
    water = boss_state("the_water")
    assert bosses.start_round(water, STORE).round.discards_left == 0


def test_manacle_takes_a_card_off_the_hand_size():
    assert bosses.hand_size_delta("the_manacle") == -1
    assert bosses.hand_size_delta(None) == 0


def test_eye_forbids_a_repeated_hand_type_and_mouth_allows_only_the_first():
    eye = replace(
        boss_state("the_eye"),
        round=replace(boss_state("the_eye").round, hand_types=(HandType.PAIR,)),
    )
    assert not bosses.play_type_allowed(eye, HandType.PAIR)
    assert bosses.play_type_allowed(eye, HandType.HIGH_CARD)
    mouth = boss_state("the_mouth")
    mouth = replace(mouth, round=replace(mouth.round, hand_types=(HandType.PAIR,)))
    assert bosses.play_type_allowed(mouth, HandType.PAIR)
    assert not bosses.play_type_allowed(mouth, HandType.HIGH_CARD)


def test_flint_halves_chips_and_mult_rounding_up():
    state = boss_state("the_flint")
    levels = bosses.scoring_levels(state)
    assert levels[HandType.HIGH_CARD] == HandLevel(level=1, chips=3, mult=1)


def test_tooth_costs_a_dollar_per_card_played():
    state = boss_state("the_tooth")
    after = bosses.after_play(state, STORE, tuple(state.round.hand[:3]), HandType.PAIR)
    assert after.money == state.money - 3


def test_ox_takes_money_when_the_fixed_hand_is_played():
    state = replace(boss_state("the_ox"), ox_hand=HandType.PAIR, money=30)
    assert bosses.after_play(state, STORE, (card("AH"),), HandType.PAIR).money == 0
    assert bosses.after_play(state, STORE, (card("AH"),), HandType.FLUSH).money == 30


def test_ox_fixes_the_most_played_hand_for_the_ante():
    state = replace(boss_state("the_ox"), hand_play_counts={HandType.FLUSH: 4, HandType.PAIR: 1})
    assert bosses.fix_ox_hand(state).ox_hand is HandType.FLUSH


def test_arm_lowers_the_played_hand_level_but_not_below_one():
    state = boss_state("the_arm")
    raised = replace(state, hand_levels={**state.hand_levels, HandType.PAIR: HandLevel(2, 25, 3)})
    after = bosses.after_play(raised, STORE, (card("AH"),), HandType.PAIR)
    assert after.hand_levels[HandType.PAIR].level == 1
    again = bosses.after_play(after, STORE, (card("AH"),), HandType.PAIR)
    assert again.hand_levels[HandType.PAIR].level == 1


def test_hook_picks_two_cards_and_serpent_draws_at_least_three():
    hooked = boss_state("the_hook")
    positions, _ = bosses.hook_discards(hooked, hooked.round.hand)
    assert len(positions) == 2 and len(set(positions)) == 2
    serpent = boss_state("the_serpent")
    assert bosses.draws_after_play(serpent, 0) == 3
    assert bosses.draws_after_play(serpent, 5) == 5


def test_amber_acorn_shuffles_jokers_only_at_blind_start():
    state = boss_state("amber_acorn")
    assert bosses.start_round(state, STORE).jokers == state.jokers  # no jokers: nothing to do


def test_house_fish_and_mark_only_turn_cards_face_down():
    house = boss_state("the_house")
    dealt, _ = bosses.deal(house, house.round.hand, first_hand=True, after_play=False)
    assert all(c.face_down for c in dealt)
    fish = boss_state("the_fish")
    dealt, _ = bosses.deal(fish, fish.round.hand, first_hand=False, after_play=True)
    assert all(c.face_down for c in dealt)
    mark = boss_state("the_mark")
    dealt, _ = bosses.deal(mark, mark.round.hand, first_hand=False, after_play=False)
    assert [c.face_down for c in dealt] == [False, True, True, True, False, False]
    wall = boss_state("the_wall")
    dealt, _ = bosses.deal(wall, wall.round.hand, first_hand=True, after_play=True)
    assert not any(c.face_down or c.debuffed for c in dealt)


def test_wheel_turns_one_in_seven_face_down_and_two_in_seven_with_oops():
    """The Wheel: 1 in 7 per drawn card; Oops! All 6s makes it 2 in 7 (design.md Q14)."""
    wheel = boss_state("the_wheel", texts=tuple(["2C"] * 700))
    plain, _ = bosses.deal(wheel, wheel.round.hand, first_hand=False, after_play=False)
    doubled, _ = bosses.deal(
        wheel, wheel.round.hand, first_hand=False, after_play=False, odds_doubled=True
    )
    assert 60 <= sum(c.face_down for c in plain) <= 140  # 100 expected
    assert 150 <= sum(c.face_down for c in doubled) <= 250  # 200 expected


def test_engine_passes_oops_all_6s_to_the_wheel_draw():
    seen = {False: 0, True: 0}
    for oops in (False, True):
        for seed in range(60):
            state = boss_state("the_wheel")
            state = replace(
                state,
                rng=started_run(seed, STORE).rng,
                jokers=(make_joker("oops_all_6s"),) if oops else (),
            )
            out = step(state, STORE, PlayCards((0,))).state
            if out.round is not None:
                seen[oops] += sum(c.face_down for c in out.round.hand)
    assert seen[True] > seen[False]
