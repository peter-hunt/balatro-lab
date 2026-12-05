"""M5: shop editions, playing-card packs, Overstock Plus restock, pack and card weights,
and the upgraded-voucher rule (docs/shop.md, docs/roadmap.md section M5)."""
from __future__ import annotations

from dataclasses import replace

from balatro import consumables, packs, shop, vouchers
from balatro.actions import OpenPack, PickPackItem
from balatro.cards import Deck
from balatro.content.loader import load_content
from balatro.engine import legal_actions, step
from balatro.enums import Phase, Rank, Suit
from balatro.rng import RngState
from balatro.state import Offer
from tests.helpers import started_run
from tests.test_shop import _in_shop

STORE = load_content()


def _shop_with_seed(seed: int):
    state = replace(started_run(1, STORE), rng=RngState.from_seed(seed))
    return shop.generate_shop(state, STORE)


# --- step 1: editions in shop offers ----------------------------------------------------------


def test_shop_jokers_can_be_offered_with_an_edition_and_price_it_with_the_edition_cost():
    editions = set()
    for seed in range(300):
        for offer in _shop_with_seed(seed).shop.offers:
            if offer is None or offer.kind != "joker":
                continue
            editions.add(offer.edition)
            cost = STORE.jokers[offer.item_id].cost
            extra = STORE.editions[offer.edition].cost_joker or 0
            if "rental" not in offer.stickers:
                assert offer.price == cost + extra
    assert editions - {"base"}  # some non-base editions are drawn
    assert editions <= {"base", "foil", "holographic", "polychrome", "negative"}


def test_consumable_offers_never_carry_an_edition():
    for seed in range(100):
        for offer in _shop_with_seed(seed).shop.offers:
            if offer is not None and offer.kind in ("tarot", "planet", "spectral"):
                assert offer.edition == "base"


# --- step 2: playing-card packs ---------------------------------------------------------------


def test_standard_pack_choices_are_playing_cards_and_pickable():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "standard_normal", 4)], money=4, random_slots=0
    )
    opened = step(state, STORE, OpenPack(0)).state
    assert len(opened.pack.choices) == 3
    assert all(c.kind == "playing_card" and c.card is not None for c in opened.pack.choices)
    assert all(PickPackItem(i) in legal_actions(opened) for i in range(3))


def test_taking_a_playing_card_adds_that_card_to_the_deck_and_closes_the_pack():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "standard_normal", 4)], money=4, random_slots=0
    )
    opened = step(state, STORE, OpenPack(0)).state
    card = opened.pack.choices[1].card
    before = len(opened.deck_cards)
    after = step(opened, STORE, PickPackItem(1)).state
    assert len(after.deck_cards) == before + 1
    assert after.deck_cards[-1] == card
    assert after.pack is None
    assert after.phase is Phase.SHOP


def test_a_mega_standard_pack_allows_two_card_picks():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "standard_mega", 8)], money=8, random_slots=0
    )
    opened = step(state, STORE, OpenPack(0)).state
    once = step(opened, STORE, PickPackItem(0)).state
    assert once.pack is not None and once.pack.picks_remaining == 1
    twice = step(once, STORE, PickPackItem(0)).state
    assert twice.pack is None
    assert len(twice.deck_cards) == len(opened.deck_cards) + 2


def test_standard_pack_cards_are_valid_and_show_every_modifier_kind():
    enhancements, seals, editions = set(), set(), set()
    for seed in range(60):
        state = replace(started_run(3, STORE), rng=RngState.from_seed(seed))
        state = _in_shop(state, [Offer("pack", "standard_jumbo", 6)], money=6, random_slots=0)
        opened = packs.open_pack(state, STORE, 0)
        for choice in opened.pack.choices:
            card = choice.card
            assert isinstance(card.rank, Rank) and isinstance(card.suit, Suit)
            if card.enhancement:
                enhancements.add(card.enhancement)
            if card.seal:
                seals.add(card.seal)
            if card.edition:
                editions.add(card.edition)
    assert enhancements <= set(STORE.enhancements)
    assert seals <= set(STORE.seals)
    assert editions <= {"foil", "holographic", "polychrome"}  # never Negative on a card
    assert enhancements and seals and editions


def test_standard_pack_card_draws_are_deterministic_for_a_seed():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "standard_normal", 4)], money=4, random_slots=0
    )
    assert packs.open_pack(state, STORE, 0).pack == packs.open_pack(state, STORE, 0).pack


def test_zero_card_odds_give_plain_cards():
    odds = replace(
        STORE.shop,
        pack_card_enhance_pct=0.0,
        pack_card_seal_pct=0.0,
        pack_card_edition_pct=0.0,
    )
    store = replace(STORE, shop=odds)
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "standard_jumbo", 6)], money=6, random_slots=0
    )
    opened = packs.open_pack(state, store, 0)
    for choice in opened.pack.choices:
        assert choice.card.enhancement is None
        assert choice.card.seal is None
        assert choice.card.edition is None


def test_aura_is_already_implemented_and_targets_one_card():
    assert consumables.implemented(STORE, "aura")
    assert consumables.target_bounds(STORE, "aura") == (1, 1)


def test_a_playing_card_from_a_pack_is_not_a_hand_target():
    state = _in_shop(
        started_run(3, STORE), [Offer("pack", "standard_normal", 4)], money=4, random_slots=0
    )
    opened = packs.open_pack(state, STORE, 0)
    assert all(not c.target_count for c in opened.pack.choices)
    assert Deck.standard().cards == started_run(3, STORE).deck_cards


# --- step 3: Overstock Plus restock -----------------------------------------------------------


def test_overstock_plus_refills_the_empty_random_slots_after_a_purchase():
    state = _in_shop(
        started_run(3, STORE),
        [
            Offer("planet", "mercury", 3),
            Offer("planet", "venus", 3),
            Offer("pack", "arcana_normal", 4),
        ],
        money=20,
        random_slots=2,
        vouchers=frozenset({"overstock_plus"}),
    )
    bought = shop.buy(state, STORE, 0)
    assert bought.shop.offers[0] is not None  # refilled
    assert bought.shop.offers[1] is not None and bought.shop.offers[1].item_id == "venus"
    assert bought.shop.offers[2].kind == "pack"  # packs are not refilled
    assert bought.shop.random_slots == 2


def test_without_overstock_plus_a_bought_slot_stays_empty():
    state = _in_shop(
        started_run(3, STORE),
        [Offer("planet", "mercury", 3), Offer("planet", "venus", 3)],
        money=20,
        random_slots=2,
    )
    bought = shop.buy(state, STORE, 0)
    assert bought.shop.offers[0] is None


def test_overstock_plus_refill_draws_from_the_random_card_pool():
    state = _in_shop(
        started_run(3, STORE),
        [Offer("planet", "mercury", 3), Offer("planet", "venus", 3)],
        money=20,
        random_slots=2,
        vouchers=frozenset({"overstock_plus"}),
    )
    bought = shop.buy(state, STORE, 0)
    assert bought.shop.offers[0].kind in ("joker", "tarot", "planet", "spectral")


# --- step 5: weights --------------------------------------------------------------------------


def test_tarot_and_planet_merchant_weights_are_the_shop_page_values():
    base = started_run(3, STORE)
    merchant = replace(base, vouchers=frozenset({"tarot_merchant", "planet_merchant"}))
    tycoon = replace(base, vouchers=frozenset({"tarot_tycoon", "planet_tycoon"}))
    weights = dict(shop._card_weights(merchant, STORE))
    assert weights["tarot"] == 9.6 and weights["planet"] == 9.6
    weights = dict(shop._card_weights(tycoon, STORE))
    assert weights["tarot"] == 32 and weights["planet"] == 32
    plain = dict(shop._card_weights(base, STORE))
    assert plain == {"joker": 20.0, "tarot": 4.0, "planet": 4.0}


def test_pack_kind_weights_match_the_wiki_table():
    weights = {(p.kind, p.size): p.weight for p in STORE.packs.values()}
    assert weights[("arcana", "normal")] == 4
    assert weights[("buffoon", "mega")] == 0.15
    assert weights[("spectral", "jumbo")] == 0.3
    assert sum(w for (k, s), w in weights.items() if k == "standard") == 6.5


# --- step 6: upgraded vouchers -----------------------------------------------------------------


def test_an_upgraded_voucher_is_refused_even_with_its_base_owned():
    state = started_run(3, STORE)
    owned = replace(state, vouchers=frozenset({"overstock"}))
    try:
        vouchers.purchase_voucher(owned, STORE, "overstock_plus")
    except ValueError as err:
        assert "locked" in str(err)
    else:
        raise AssertionError("upgraded voucher should be refused")


def test_shop_never_offers_an_upgraded_voucher():
    for seed in range(50):
        state = _shop_with_seed(seed)
        for offer in state.shop.offers:
            if offer is not None and offer.kind == "voucher":
                assert STORE.vouchers[offer.item_id].tier == "base"
