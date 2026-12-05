"""Boss selection and rerolls (blinds.py), skipping and skip tags (engine.py, tags.py)."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import blinds, tags
from balatro.actions import LeaveShop, PlayCards, RerollBoss, SelectBlind
from balatro.blinds import BlindInfo
from balatro.content.loader import load_content
from balatro.engine import legal_actions, new_run, step
from balatro.enums import BlindKind, Phase

STORE = load_content()


def _win(state):
    """Make the current round trivially winnable, then play one hand to win it."""
    r = state.round
    easy = replace(
        r, blind=BlindInfo(r.blind.kind, r.blind.ante, target_chips=1, boss_id=r.blind.boss_id)
    )
    return step(replace(state, round=easy), STORE, PlayCards((0,))).state


def _blind_select(seed: int = 5, next_blind: BlindKind = BlindKind.SMALL):
    """Ante 1 at a blind select, with the given blind next (no round in progress)."""
    return replace(
        new_run(seed, STORE), phase=Phase.BLIND_SELECT, round=None, next_blind=next_blind
    )


def _with(state, **changes):
    return replace(state, **changes)


# --- content ---------------------------------------------------------------------------------


def test_tags_load_all_24_and_nine_wait_for_ante_2():
    assert len(STORE.tags) == 24
    assert sum(1 for t in STORE.tags.values() if t.min_ante == 2) == 9


# --- boss pool and draw ----------------------------------------------------------------------


def test_ante_one_has_eight_bosses_and_ante_eight_only_showdown_bosses():
    ante_1 = {b.id for b in blinds.boss_pool(STORE, 1)}
    assert len(ante_1) == 8
    assert "the_wall" not in ante_1 and "the_ox" not in ante_1  # min ante 2 and 6
    ante_8 = {b.id for b in blinds.boss_pool(STORE, 8)}
    assert ante_8 == {
        "amber_acorn",
        "verdant_leaf",
        "violet_vessel",
        "crimson_heart",
        "cerulean_bell",
    }


def test_new_run_names_the_ante_one_boss_and_counts_it_once():
    state = new_run(7, STORE)
    assert state.ante_boss in {b.id for b in blinds.boss_pool(STORE, 1)}
    assert sum(state.boss_counts.values()) == 1
    assert state.boss_counts == {state.ante_boss: 1}


def test_boss_draw_prefers_the_fewest_appearances():
    # Every eligible boss but one has already appeared: that one must be drawn.
    pool = [b.id for b in blinds.boss_pool(STORE, 1)]
    counts = {bid: 1 for bid in pool}
    counts[pool[3]] = 0
    boss, _ = blinds.choose_boss(STORE, 1, new_run(1, STORE).rng, counts)
    assert boss == pool[3]


def test_no_boss_repeats_until_every_eligible_boss_has_appeared():
    state = new_run(11, STORE)
    pool = {b.id for b in blinds.boss_pool(STORE, 1)}
    seen = [state.ante_boss]
    for _ in range(len(pool) - 1):
        state = blinds.reroll_boss(state, STORE, paid=False)
        seen.append(state.ante_boss)
    assert set(seen) == pool  # eight draws, eight different bosses


def test_boss_target_uses_the_boss_multiplier():
    assert blinds.target_chips(STORE, 2, BlindKind.BOSS, "white", "the_wall") == 3200
    assert blinds.target_chips(STORE, 2, BlindKind.BOSS, "white", "the_needle") == 800
    assert blinds.target_chips(STORE, 8, BlindKind.BOSS, "white", "violet_vessel") == 300000
    with pytest.raises(KeyError):
        blinds.target_chips(STORE, 2, BlindKind.BOSS, "white", "the_plant_typo")


def test_a_round_is_started_with_the_ante_boss():
    state = step(new_run(7, STORE), STORE, SelectBlind()).state  # play the small blind
    state = _win(state)
    state = step(state, STORE, LeaveShop()).state  # the big blind is next
    state = step(state, STORE, SelectBlind(skip=True)).state  # skip the big: boss is next
    assert state.next_blind is BlindKind.BOSS
    state = step(state, STORE, SelectBlind()).state
    assert state.round.blind.kind is BlindKind.BOSS
    assert state.round.blind.boss_id == state.ante_boss


# --- rerolling the boss ----------------------------------------------------------------------


def _at_boss_select(seed: int = 9, **changes):
    state = _blind_select(seed)
    state = _with(state, next_blind=BlindKind.BOSS, money=50, **changes)
    return state


def test_reroll_needs_a_voucher_money_and_a_boss_next():
    state = _at_boss_select()
    assert RerollBoss() not in legal_actions(state)  # no voucher
    with_dc = _at_boss_select(vouchers=frozenset({"directors_cut"}))
    assert RerollBoss() in legal_actions(with_dc)
    poor = _with(with_dc, money=9)
    assert RerollBoss() not in legal_actions(poor)
    small = _with(with_dc, next_blind=BlindKind.SMALL)
    assert RerollBoss() not in legal_actions(small)


def test_directors_cut_allows_one_paid_reroll_per_ante():
    state = _at_boss_select(vouchers=frozenset({"directors_cut"}))
    result = step(state, STORE, RerollBoss())
    assert result.state.money == 40
    assert result.state.boss_rerolls_used == 1
    assert RerollBoss() not in legal_actions(result.state)


def test_retcon_allows_unlimited_paid_rerolls():
    state = _at_boss_select(vouchers=frozenset({"directors_cut", "retcon"}))
    for _ in range(3):
        state = step(state, STORE, RerollBoss()).state
    assert state.money == 20
    assert state.boss_rerolls_used == 3
    assert RerollBoss() in legal_actions(state)


def test_reroll_counts_the_old_boss_as_an_appearance():
    state = _at_boss_select(vouchers=frozenset({"retcon"}))
    old = state.ante_boss
    new = step(state, STORE, RerollBoss()).state
    assert new.boss_counts[old] == 1
    assert sum(new.boss_counts.values()) == 2


def test_new_ante_resets_the_reroll_limit():
    state = _at_boss_select(vouchers=frozenset({"directors_cut"}), boss_rerolls_used=1)
    assert not blinds.voucher_rerolls_left(state)
    assert blinds.voucher_rerolls_left(blinds.assign_boss(state, STORE))


def test_showdown_ante_rerolls_into_showdown_bosses():
    state = _at_boss_select(vouchers=frozenset({"retcon"}))
    state = _with(state, ante=8)
    state = blinds.assign_boss(state, STORE)
    rerolled = blinds.reroll_boss(state, STORE, paid=False)
    showdown = {b.id for b in blinds.boss_pool(STORE, 8)}
    assert rerolled.ante_boss in showdown


# --- skipping --------------------------------------------------------------------------------


def test_skip_is_offered_for_small_and_big_but_never_the_boss():
    state = _blind_select(next_blind=BlindKind.BIG)
    assert SelectBlind(skip=True) in legal_actions(state)
    boss = _with(state, next_blind=BlindKind.BOSS)
    assert SelectBlind(skip=True) not in legal_actions(boss)


def test_skipping_small_gives_a_tag_and_moves_to_the_big_blind_without_a_round():
    state = _blind_select(next_blind=BlindKind.SMALL)
    result = step(state, STORE, SelectBlind(skip=True))
    s = result.state
    assert s.phase is Phase.BLIND_SELECT and s.round is None
    assert s.next_blind is BlindKind.BIG
    assert s.skipped_blinds == 1
    assert s.ante == 1
    tag_id = result.info["tag"]
    assert result.info["skipped"] == "small"
    # Held when its effect waits for later; otherwise applied at once (money or counters).
    assert tag_id in s.tags or STORE.tags[tag_id].effect in tags.IMPLEMENTED_EFFECTS


def test_skipping_big_leads_to_the_boss_and_skips_the_shop():
    state = _blind_select(next_blind=BlindKind.BIG)
    s = step(state, STORE, SelectBlind(skip=True)).state
    assert s.next_blind is BlindKind.BOSS
    assert s.phase is Phase.BLIND_SELECT


def test_skipped_blinds_do_not_count_as_shops():
    state = _blind_select()
    before = state.shops_visited
    s = step(state, STORE, SelectBlind(skip=True)).state
    assert s.shops_visited == before


# --- tags ------------------------------------------------------------------------------------


def test_economy_tag_doubles_money_up_to_forty():
    state = _with(new_run(1, STORE), money=10)
    assert tags.gain_tag(state, STORE, "economy_tag").money == 20
    assert tags.gain_tag(_with(state, money=100), STORE, "economy_tag").money == 140


def test_speed_handy_and_garbage_read_the_run_counters():
    state = _with(new_run(1, STORE), money=0, skipped_blinds=2, hands_played=5, unused_discards=3)
    assert tags.gain_tag(state, STORE, "speed_tag").money == 10
    assert tags.gain_tag(state, STORE, "handy_tag").money == 5
    assert tags.gain_tag(state, STORE, "garbage_tag").money == 3


def test_boss_tag_rerolls_the_boss_for_free_and_not_against_the_limit():
    state = _at_boss_select(vouchers=frozenset({"directors_cut"}))
    s = tags.gain_tag(state, STORE, "boss_tag")
    assert s.money == state.money
    assert s.boss_rerolls_used == 0
    assert s.boss_counts[state.ante_boss] == 1


def test_juggle_adds_hand_size_to_the_next_round_only():
    state = _with(new_run(1, STORE), phase=Phase.BLIND_SELECT, round=None)
    state = tags.gain_tag(state, STORE, "juggle_tag")
    state = step(state, STORE, SelectBlind()).state
    assert len(state.round.hand) == 8 + 3
    assert state.round.hand_size == 8 + 3
    assert state.tags == ()  # used up when the round started


def test_investment_pays_twenty_five_when_the_boss_is_won():
    state = _at_boss_select(seed=4)
    state = tags.gain_tag(state, STORE, "investment_tag")
    state = step(state, STORE, SelectBlind()).state
    money_before = state.money
    won = _win(state)
    assert won.phase is Phase.SHOP
    assert won.money >= money_before + 25
    assert "investment_tag" not in won.tags


def test_double_tag_copies_the_next_tag_once_and_is_used_up():
    state = _with(new_run(1, STORE), money=10)
    state = tags.gain_tag(state, STORE, "double_tag")
    assert state.tags == ("double_tag",)
    state = tags.gain_tag(state, STORE, "economy_tag")
    assert state.money == 40  # economy applied twice: 10 -> 20 -> 40
    assert state.tags == ()


def test_double_tag_is_not_copied_by_double_tag():
    state = tags.gain_tag(new_run(1, STORE), STORE, "double_tag")
    state = tags.gain_tag(state, STORE, "double_tag")
    assert state.tags == ("double_tag", "double_tag")


def test_shop_and_pack_tags_wait_in_the_list_unapplied():
    state = _with(new_run(1, STORE), money=10)
    s = tags.gain_tag(state, STORE, "coupon_tag")
    assert s.money == 10
    assert s.tags == ("coupon_tag",)


def test_tags_are_drawn_from_the_ante_pool_only():
    state = _blind_select()
    drawn = set()
    for _ in range(300):
        tag, state = tags.draw_tag(state, STORE)
        drawn.add(tag)
    assert not drawn & {t.id for t in STORE.tags.values() if t.min_ante == 2}
    assert len(drawn) == 15
