"""Shop, pack and joker tags (roadmap M6): tags.py applies them, and shop.py / engine.py hook in.

Tags are gained on a skip (gain_tag) and applied in order: immediate tags at once (Top-up,
Orbital), shop tags when the next shop is entered (enter_shop, called from the round end).
"""
from __future__ import annotations

from dataclasses import replace

from balatro import packs, shop, tags
from balatro.actions import PlayCards, SelectBlind
from balatro.blinds import BlindInfo
from balatro.content.loader import load_bundle, load_content, validate
from balatro.content.registry import Registry
from balatro.engine import new_run, step
from balatro.enums import HandType, Phase

STORE = load_content()


def _shop_after(state, *tag_ids: str):
    """Gain these tags, then enter the shop (as a round end does)."""
    for tag_id in tag_ids:
        state = tags.gain_tag(state, STORE, tag_id)
    return tags.enter_shop(state, STORE)


def _fresh(seed: int = 3):
    return new_run(seed, STORE)


def _kind_slots(state, kind: str) -> list[int]:
    assert state.shop is not None
    return [i for i, o in enumerate(state.shop.offers) if o is not None and o.kind == kind]


# --- loader and registry ---------------------------------------------------------------------


def test_every_tag_effect_is_applied_or_held_by_a_handler():
    """No tag warning from the content validator: every effect in tags.yaml is implemented."""
    report = validate(load_bundle())
    assert [w for w in report.warnings if w.startswith("tags:")] == []
    for tag in STORE.tags.values():
        assert tag.effect in tags.IMPLEMENTED_EFFECTS, tag.id


def test_pack_tags_point_at_real_packs():
    for pack_id in tags.PACK_TAGS.values():
        assert pack_id in STORE.packs, pack_id


# --- coupon and D6 --------------------------------------------------------------------------


def test_coupon_makes_shop_cards_and_packs_free_but_not_vouchers():
    state = _shop_after(_fresh(), "coupon_tag")
    assert state.tags == ()
    assert state.shop is not None
    for offer in state.shop.offers:
        assert offer is not None
        if offer.kind == "voucher":
            assert not offer.free
            assert shop.offer_price(state, offer) > 0
        else:
            assert offer.free
            assert shop.offer_price(state, offer) == 0


def test_coupon_free_pack_can_be_opened_for_nothing():
    state = _shop_after(_fresh(), "coupon_tag")
    slot = _kind_slots(state, "pack")[0]
    money = state.money
    opened = packs.open_pack(state, STORE, slot)
    assert opened.money == money
    assert opened.pack is not None


def test_d6_makes_the_first_reroll_cost_nothing():
    state = _shop_after(_fresh(), "d6_tag")
    assert state.tags == ()
    assert state.shop is not None and state.shop.reroll_cost == 0
    state = replace(state, money=0)
    rerolled = shop.reroll(state, STORE)
    assert rerolled.money == 0
    assert rerolled.shop is not None
    assert rerolled.shop.reroll_cost == STORE.shop.reroll_increase


def test_without_d6_the_reroll_starts_at_the_base_cost():
    state = _shop_after(_fresh())
    assert state.shop is not None
    assert state.shop.reroll_cost == STORE.shop.reroll_base_cost


# --- voucher ---------------------------------------------------------------------------------


def test_voucher_tag_adds_one_free_voucher_that_survives_a_reroll():
    base = _shop_after(_fresh())
    state = _shop_after(_fresh(), "voucher_tag")
    assert state.shop is not None and base.shop is not None
    assert len(state.shop.offers) == len(base.shop.offers) + 1
    extra = state.shop.offers[-1]
    assert extra is not None and extra.kind == "voucher" and extra.free
    rerolled = shop.reroll(replace(state, money=5), STORE)
    assert rerolled.shop is not None
    assert rerolled.shop.offers[-1] == extra


def test_voucher_tag_voucher_is_bought_for_nothing():
    state = _shop_after(_fresh(), "voucher_tag")
    assert state.shop is not None
    slot = len(state.shop.offers) - 1
    bought = shop.buy(state, STORE, slot)
    assert bought.money == state.money
    assert bought.vouchers >= state.vouchers
    assert len(bought.vouchers) == len(state.vouchers) + 1


# --- pack tags -------------------------------------------------------------------------------


def test_each_pack_tag_adds_a_free_pack_of_its_kind():
    for effect, pack_id in tags.PACK_TAGS.items():
        tag_id = next(t.id for t in STORE.tags.values() if t.effect == effect)
        state = _shop_after(_fresh(), tag_id)
        assert state.shop is not None
        last = state.shop.offers[-1]
        assert last is not None and last.kind == "pack" and last.item_id == pack_id, effect
        assert last.free
        assert shop.offer_price(state, last) == 0


def test_double_charm_tag_gives_two_free_mega_arcana_packs():
    state = _shop_after(_fresh(), "double_tag", "charm_tag")
    assert state.shop is not None
    free_packs = [o for o in state.shop.offers if o is not None and o.kind == "pack" and o.free]
    assert [o.item_id for o in free_packs] == ["arcana_mega", "arcana_mega"]


def test_a_pack_tag_is_only_used_by_the_next_shop():
    state = tags.gain_tag(_fresh(), STORE, "ethereal_tag")
    assert state.tags == ("ethereal_tag",)
    state = tags.enter_shop(state, STORE)
    assert state.tags == ()


# --- immediate tags: Top-up and Orbital --------------------------------------------------------


def test_top_up_creates_implemented_common_jokers_at_once():
    pool = [j for j in shop.joker_pool(STORE, "common", set()) if shop.joker_implemented(STORE, j)]
    state = tags.gain_tag(_fresh(), STORE, "top_up_tag")
    assert state.tags == ()
    created = state.jokers
    assert len(created) == min(2, len(pool))
    for joker in created:
        assert STORE.jokers[joker.id].rarity == "common"
        assert shop.joker_implemented(STORE, joker.id)


def test_top_up_with_no_room_creates_nothing():
    state = _fresh()
    state = replace(state, rules=replace(state.rules, joker_slots=0))
    state = tags.gain_tag(state, STORE, "top_up_tag")
    assert state.jokers == ()
    assert state.tags == ()


def test_orbital_levels_one_hand_by_three():
    state = _fresh()
    before = {ht: lvl.level for ht, lvl in state.hand_levels.items()}
    state = tags.gain_tag(state, STORE, "orbital_tag")
    changed = [(ht, lvl.level) for ht, lvl in state.hand_levels.items() if lvl.level != before[ht]]
    assert len(changed) == 1
    _, level = changed[0]
    assert level == 4
    assert isinstance(changed[0][0], HandType)


# --- joker tags ------------------------------------------------------------------------------


def _with_start_unlock(joker_id: str):
    """A store copy where one joker is drawable in a fresh profile (the shop only draws 'start')."""
    items = {jid: STORE.jokers[jid] for jid in STORE.jokers}
    items[joker_id] = replace(items[joker_id], unlock="start")
    return replace(STORE, jokers=Registry.from_mapping("joker", items))


def test_rare_tag_gives_a_free_implemented_rare_joker_in_slot_zero():
    store = _with_start_unlock("vagabond")  # any rare joker: the pick is the shop's, not fixed
    state = tags.gain_tag(_fresh(), store, "rare_tag")
    state = tags.enter_shop(state, store)
    assert state.tags == ()
    assert state.shop is not None
    first = state.shop.offers[0]
    assert first is not None and first.kind == "joker" and first.free
    assert first.implemented and store.jokers[first.item_id].rarity == "rare"
    assert shop.offer_price(state, first) == 0


def test_rare_tag_waits_when_no_fresh_profile_rare_joker_is_implemented():
    # The shop draws only jokers unlocked at the start, and no implemented rare is one of them.
    rare_ok = [
        j.id
        for j in STORE.jokers.values()
        if j.rarity == "rare" and j.unlock == "start" and shop.joker_implemented(STORE, j.id)
    ]
    state = _shop_after(_fresh(), "rare_tag")
    if rare_ok:
        assert state.tags == ()
    else:
        assert state.tags == ("rare_tag",)


def test_uncommon_tag_waits_when_no_uncommon_joker_is_implemented():
    state = _shop_after(_fresh(), "uncommon_tag")
    uncommon_ok = [
        j.id
        for j in STORE.jokers.values()
        if j.rarity == "uncommon" and j.unlock == "start" and shop.joker_implemented(STORE, j.id)
    ]
    if uncommon_ok:
        assert state.tags == ()
    else:
        assert state.tags == ("uncommon_tag",)


def test_edition_joker_tag_applies_to_a_base_joker_or_waits():
    for tag_id, edition in (
        ("negative_tag", "negative"),
        ("foil_tag", "foil"),
        ("holographic_tag", "holographic"),
        ("polychrome_tag", "polychrome"),
    ):
        state = _shop_after(_fresh(), tag_id)
        assert state.shop is not None
        jokers = [
            o
            for o in state.shop.offers
            if o is not None and o.kind == "joker" and o.edition == edition
        ]
        if jokers:
            assert state.tags == ()
            assert jokers[0].free and jokers[0].implemented
            assert shop.offer_price(state, jokers[0]) == 0
        else:
            assert state.tags == (tag_id,)


# --- hand-off through the engine -------------------------------------------------------------


def _win_round(state):
    r = state.round
    assert r is not None
    easy = replace(
        r, blind=BlindInfo(r.blind.kind, r.blind.ante, target_chips=1, boss_id=r.blind.boss_id)
    )
    return step(replace(state, round=easy), STORE, PlayCards((0,))).state


def test_coupon_applies_to_the_shop_entered_after_a_won_round():
    start = tags.gain_tag(_fresh(), STORE, "coupon_tag")
    playing = step(start, STORE, SelectBlind(skip=False)).state
    won = _win_round(playing)
    assert won.phase is Phase.SHOP
    assert won.tags == ()
    assert won.shop is not None
    assert all(o.free for o in won.shop.offers if o is not None and o.kind != "voucher")
