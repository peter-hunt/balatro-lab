"""Shop generation, prices, rerolls, buying, selling, and booster packs (docs/shop.md)."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import packs, shop
from balatro.actions import (
    BuyOffer,
    LeaveShop,
    OpenPack,
    PickPackItem,
    PlayCards,
    Reroll,
    SellJoker,
    SkipPack,
)
from balatro.blinds import BlindInfo
from balatro.content.loader import load_content
from balatro.engine import legal_actions, step
from balatro.enums import BlindKind, Phase
from balatro.rng import RngState
from balatro.state import Offer, PackChoice, PackState, ShopState
from tests.helpers import started_run

STORE = load_content()


def _in_shop(state, offers, money=20, random_slots=2, vouchers=frozenset(), jokers=()):
    """A shop with exactly these offers, for tests that need known slots."""
    return replace(
        state,
        phase=Phase.SHOP,
        round=None,
        money=money,
        vouchers=vouchers,
        jokers=jokers,
        shop=ShopState(offers=tuple(offers), reroll_cost=5, random_slots=random_slots),
    )


def _visit_shop(seed=3):
    """Win the first small blind to enter a real generated shop."""
    state = started_run(seed, STORE)
    easy = replace(state.round, blind=BlindInfo(BlindKind.SMALL, 1, target_chips=1))
    return step(replace(state, round=easy), STORE, PlayCards((0,))).state


# --- rounding and prices -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"), [(8.5, 8), (8.25, 8), (7.6, 8), (3.75, 4), (2.5, 2), (2.0, 2)]
)
def test_round_half_down(value, expected):
    assert shop._round_half_down(value) == expected


def test_clearance_and_liquidation_discount_all_shop_prices():
    base = started_run(3, STORE)
    joker = Offer("joker", "joker", 5)
    assert shop.offer_price(base, joker) == 5
    clearance = replace(base, vouchers=frozenset({"clearance_sale"}))
    assert shop.offer_price(clearance, joker) == 4  # 3.75 rounds to 4
    liquidation = replace(base, vouchers=frozenset({"liquidation"}))
    assert shop.offer_price(liquidation, joker) == 2  # 2.5 rounds half down to 2
    assert shop.offer_price(liquidation, Offer("pack", "arcana_normal", 4)) == 2


def test_sell_value_is_half_the_buy_cost_rounded_down_and_at_least_one():
    base = started_run(3, STORE)
    cheap = replace(base, jokers=(_joker("joker"),))
    assert shop.sell_value(cheap, STORE, 0) == 1  # cost 2 -> 1
    expensive = replace(base, jokers=(_joker("joker"),), money=0)
    liquidation = replace(expensive, vouchers=frozenset({"liquidation"}))
    assert shop.sell_value(liquidation, STORE, 0) == 1  # buy 1, half is 0, minimum is 1


def test_reroll_base_cost_drops_with_surplus_and_glut():
    base = started_run(3, STORE)
    assert shop.reroll_cost_base(base, STORE) == 5
    surplus = replace(base, vouchers=frozenset({"reroll_surplus"}))
    assert shop.reroll_cost_base(surplus, STORE) == 3
    glut = replace(base, vouchers=frozenset({"reroll_surplus", "reroll_glut"}))
    assert shop.reroll_cost_base(glut, STORE) == 1


# --- generation ----------------------------------------------------------------------------


def test_generated_shop_has_the_default_slot_layout():
    state = _visit_shop()
    offers = state.shop.offers
    assert state.shop.random_slots == 2
    assert len(offers) == 5
    assert [o.kind for o in offers[2:4]] == ["pack", "pack"]
    assert offers[4].kind == "voucher"


def test_overstock_adds_random_slots_and_plus_adds_one_more():
    base = started_run(3, STORE)
    assert shop.random_slot_count(base, STORE) == 2
    one = replace(base, vouchers=frozenset({"overstock"}))
    assert shop.random_slot_count(one, STORE) == 3
    two = replace(base, vouchers=frozenset({"overstock", "overstock_plus"}))
    assert shop.random_slot_count(two, STORE) == 4


def test_generation_is_deterministic_for_a_seed():
    assert _visit_shop(seed=11).shop == _visit_shop(seed=11).shop


def test_first_shop_has_a_buffoon_pack_in_its_first_pack_slot():
    state = _visit_shop()
    assert state.shops_visited == 1
    assert state.shop.offers[2].item_id == "buffoon_normal"


def test_shop_offers_only_unlocked_base_vouchers():
    state = _visit_shop()
    voucher = state.shop.offers[4]
    assert STORE.vouchers[voucher.item_id].tier == "base"
    assert voucher.item_id not in state.vouchers


def test_joker_pool_excludes_jokers_already_on_screen():
    all_common = shop.joker_pool(STORE, "common", set())
    pool_without_one = shop.joker_pool(STORE, "common", {all_common[0]})
    assert all_common[0] not in pool_without_one
    assert len(pool_without_one) == len(all_common) - 1
    assert shop.joker_pool(STORE, "common", set(all_common)) == []


def test_locked_and_legendary_jokers_are_not_drawn():
    pool = shop.joker_pool(STORE, "rare", set())
    assert pool and all(STORE.jokers[j].unlock == "start" for j in pool)
    assert all(STORE.jokers[j].cost is not None for j in pool)


# --- rerolls -------------------------------------------------------------------------------


def test_reroll_replaces_only_random_slots_and_raises_the_cost():
    state = replace(_visit_shop(), money=20)
    before = state.shop.offers
    money = state.money
    after = shop.reroll(state, STORE)
    assert after.money == money - 5
    assert after.shop.reroll_cost == 6
    assert after.shop.offers[2:] == before[2:]  # packs and voucher stay
    assert len(after.shop.offers) == len(before)


def test_reroll_needs_the_money_and_is_offered_only_when_affordable():
    state = _in_shop(started_run(3, STORE), [None, None], money=4, random_slots=0)
    assert Reroll() not in legal_actions(state)
    with pytest.raises(ValueError):
        shop.reroll(state, STORE)


# --- buying --------------------------------------------------------------------------------


def test_buying_a_joker_takes_it_into_a_slot_and_empties_the_offer():
    base = _in_shop(started_run(3, STORE), [Offer("joker", "joker", 2)], money=5, random_slots=1)
    bought = shop.buy(base, STORE, 0)
    assert [j.id for j in bought.jokers] == ["joker"]
    assert bought.money == 3
    assert bought.shop.offers == (None,)
    assert BuyOffer(0) not in legal_actions(bought)


def test_an_unimplemented_joker_is_shown_but_cannot_be_bought():
    offer = Offer("joker", "drunkard", 4, implemented=False)
    state = _in_shop(started_run(3, STORE), [offer], money=20, random_slots=1)
    assert BuyOffer(0) not in legal_actions(state)
    with pytest.raises(ValueError):
        shop.buy(state, STORE, 0)


def test_buying_needs_a_free_joker_slot():
    full = _in_shop(
        started_run(3, STORE),
        [Offer("joker", "joker", 2)],
        money=20,
        random_slots=1,
        jokers=tuple(_joker("joker") for _ in range(5)),
    )
    assert BuyOffer(0) not in legal_actions(full)
    with pytest.raises(ValueError):
        shop.buy(full, STORE, 0)


def test_buying_a_planet_or_tarot_stores_it_as_a_consumable():
    state = _in_shop(started_run(3, STORE), [Offer("planet", "pluto", 3)], money=5, random_slots=1)
    bought = shop.buy(state, STORE, 0)
    assert bought.consumables == ("pluto",)
    assert bought.money == 2


def test_a_voucher_is_bought_once_and_applies_its_rule_change():
    state = _in_shop(
        started_run(3, STORE), [Offer("voucher", "crystal_ball", 10)], money=12, random_slots=0
    )
    bought = shop.buy(state, STORE, 0)
    assert "crystal_ball" in bought.vouchers
    assert bought.rules.consumable_slots == state.rules.consumable_slots + 1
    assert bought.money == 2


def test_an_owned_voucher_is_not_offered_again():
    state = _in_shop(
        started_run(3, STORE),
        [Offer("voucher", "overstock", 10)],
        money=20,
        random_slots=0,
        vouchers=frozenset({"overstock"}),
    )
    assert BuyOffer(0) not in legal_actions(state)


def test_clearance_sale_makes_a_later_purchase_cheaper_in_the_same_shop():
    state = _in_shop(
        started_run(3, STORE),
        [Offer("voucher", "clearance_sale", 10), Offer("joker", "joker", 2)],
        money=10,
        random_slots=1,
    )
    bought = shop.buy(state, STORE, 0)  # $10 voucher, no discount yet
    assert bought.money == 0
    assert shop.offer_price(bought, Offer("joker", "joker", 2)) == 1  # 1.5 rounds half down to 1
    assert shop.offer_price(bought, Offer("pack", "x", 4)) == 3


def test_selling_a_joker_pays_its_sell_value_and_removes_it():
    state = _in_shop(started_run(3, STORE), [], money=0, random_slots=0, jokers=(_joker("joker"),))
    sold = shop.sell_joker(state, STORE, 0)
    assert sold.jokers == ()
    assert sold.money == 1
    assert SellJoker(0) in legal_actions(state)


# --- booster packs -------------------------------------------------------------------------


def test_opening_a_pack_pays_empties_its_slot_and_rolls_the_shown_count():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "arcana_normal", 4)], money=4, random_slots=0
    )
    opened = packs.open_pack(state, STORE, 0)
    assert opened.money == 0
    assert opened.shop.offers == (None,)
    assert opened.pack.pack_id == "arcana_normal"
    assert len(opened.pack.choices) == 3
    assert opened.pack.picks_remaining == 1
    assert all(c.kind == "tarot" for c in opened.pack.choices)


def test_an_arcana_pack_draws_a_hand_from_the_deck_for_its_tarots_to_act_on():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "arcana_normal", 4)], money=4, random_slots=0
    )
    opened = packs.open_pack(state, STORE, 0)
    hand = opened.pack.hand
    assert len(hand) == state.rules.hand_size  # hand-size cards, drawn from the run's deck
    assert all(card in state.deck_cards for card in hand)
    assert len(set(hand)) == len(hand)  # each card once
    for index, choice in enumerate(opened.pack.choices):
        picks = [
            a for a in legal_actions(opened) if isinstance(a, PickPackItem) and a.choice == index
        ]
        if choice.target_count > 0 and choice.implemented:
            assert picks and all(len(a.targets) <= choice.target_count for a in picks)
            assert all(0 <= t < len(hand) for a in picks for t in a.targets)
        elif not choice.implemented:
            assert PickPackItem(index) not in legal_actions(opened)
    assert SkipPack() in legal_actions(opened)


def test_a_targeted_tarot_changes_the_pack_hand_and_the_run_deck():
    from dataclasses import replace

    from balatro.engine import step
    from balatro.state import PackChoice

    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "arcana_mega", 8)], money=8, random_slots=0
    )
    opened = packs.open_pack(state, STORE, 0)
    tarot = "the_empress"  # Mid-game enhancement: Mult card on up to two cards
    choices = (PackChoice("tarot", tarot, "hand", 2),) + opened.pack.choices[1:]
    opened = replace(opened, pack=replace(opened.pack, choices=choices))
    pick = next(a for a in legal_actions(opened) if isinstance(a, PickPackItem) and a.targets)
    after = step(opened, STORE, pick).state
    chosen = [opened.pack.hand[i] for i in pick.targets]
    assert all(after.pack.hand[i].enhancement == "mult" for i in pick.targets)
    assert all(c.enhancement is None for c in chosen)
    assert sum(1 for c in after.deck_cards if c.enhancement == "mult") == len(pick.targets)


def test_skip_closes_the_pack_and_returns_to_the_shop():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "celestial_normal", 4)], money=4, random_slots=0
    )
    opened = packs.open_pack(state, STORE, 0)
    closed = step(opened, STORE, SkipPack()).state
    assert closed.pack is None
    assert closed.phase is Phase.SHOP
    assert LeaveShop() in legal_actions(closed)


def test_picking_a_planet_levels_its_hand_and_closes_a_normal_pack():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "celestial_normal", 4)], money=4, random_slots=0
    )
    opened = packs.open_pack(state, STORE, 0)
    planet = opened.pack.choices[0]
    before = opened.hand_levels[_hand(planet.item_id)]
    picked = step(opened, STORE, PickPackItem(0)).state
    after = picked.hand_levels[_hand(planet.item_id)]
    assert after.level == before.level + 1
    assert after.chips == before.chips + STORE.hands[STORE.planets[planet.item_id].hand].level_chips
    assert picked.pack is None


def test_a_mega_pack_allows_two_picks_then_closes():
    open_pack = PackState(
        pack_id="celestial_mega",
        choices=(
            PackChoice("planet", "pluto", "none", 0),
            PackChoice("planet", "mercury", "none", 0),
            PackChoice("planet", "venus", "none", 0),
        ),
        picks_remaining=2,
        return_phase=Phase.SHOP,
    )
    state = replace(_in_shop(started_run(3, STORE), [], money=0, random_slots=0), pack=open_pack)
    once = step(state, STORE, PickPackItem(0)).state
    assert once.pack is not None and once.pack.picks_remaining == 1
    assert len(once.pack.choices) == 2
    twice = step(once, STORE, PickPackItem(0)).state
    assert twice.pack is None


def test_a_joker_from_a_pack_needs_a_free_slot():
    pack = PackState(
        pack_id="buffoon_normal",
        choices=(PackChoice("joker", "joker", "none", 0),),
        picks_remaining=1,
        return_phase=Phase.SHOP,
    )
    full = replace(
        _in_shop(started_run(3, STORE), [], money=0, random_slots=0),
        pack=pack,
        jokers=tuple(_joker("joker") for _ in range(5)),
    )
    assert PickPackItem(0) not in legal_actions(full)
    empty = replace(full, jokers=())
    taken = step(empty, STORE, PickPackItem(0)).state
    assert [j.id for j in taken.jokers] == ["joker"]
    assert taken.pack is None


def test_a_pack_cannot_be_opened_without_the_money():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "arcana_mega", 8)], money=7, random_slots=0
    )
    assert OpenPack(0) not in legal_actions(state)
    with pytest.raises(ValueError):
        packs.open_pack(state, STORE, 0)


def test_a_pack_slot_can_be_opened_from_a_generated_shop():
    state = replace(_visit_shop(), money=20)
    assert any(isinstance(a, OpenPack) for a in legal_actions(state))


def test_a_fresh_joker_pack_is_drawn_from_the_joker_pool_and_is_deterministic():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "buffoon_mega", 8)], money=8, random_slots=0
    )
    first = packs.open_pack(state, STORE, 0)
    second = packs.open_pack(state, STORE, 0)
    assert first.pack == second.pack
    assert all(c.kind == "joker" for c in first.pack.choices)
    assert len(first.pack.choices) == 4


def test_rng_weighted_draw_never_picks_a_zero_weight():
    rng = RngState.from_seed(5)
    for _ in range(200):
        index, rng = rng.draw_weighted("shop", [0.0, 1.0, 0.0])
        assert index == 1


def _joker(joker_id):
    from balatro.jokers import make_joker

    return make_joker(STORE.jokers[joker_id].impl)


def _hand(planet_id):
    from balatro.enums import HandType

    return HandType(STORE.planets[planet_id].hand)


def test_a_deck_starting_voucher_applies_its_rule_change():
    # The Magic deck starts with Crystal Ball, which adds a consumable slot.
    assert STORE.decks["magic"].starting_vouchers == ("crystal_ball",)
    base = started_run(3, STORE)
    magic = started_run(3, STORE, deck="magic")
    assert "crystal_ball" in magic.vouchers
    assert magic.rules.consumable_slots == base.rules.consumable_slots + 1
