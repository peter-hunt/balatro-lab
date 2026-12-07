"""M7: vouchers with ongoing effects, the Ghost and Anaglyph decks, and the stake stickers in the
shop. Each implemented voucher and deck has a test here."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import decks, economy, modifiers, packs, shop, tags, vouchers
from balatro.actions import PlayCards
from balatro.content.loader import load_content
from balatro.engine import step
from balatro.enums import HandType, Phase
from balatro.state import Offer, ShopState
from balatro.vouchers import purchase_voucher
from tests.helpers import cards, started_run

STORE = load_content()
SEEDS = range(1, 41)


def _owning(state, *voucher_ids):
    return replace(state, vouchers=state.vouchers | frozenset(voucher_ids))


def _shop_with_pack(state, pack_id):
    offers = (Offer("pack", pack_id, 4),)
    return replace(state, phase=Phase.SHOP, money=50, shop=ShopState(offers, reroll_cost=5))


# --- Seed Money, Money Tree: interest cap --------------------------------------------------


def test_seed_money_raises_the_interest_cap_to_ten():
    state = _owning(started_run(1, STORE), "seed_money")
    state = replace(state, money=50)
    _, entries = economy.interest(state, STORE)
    assert entries == [("Interest (on $50)", 10)]


def test_without_seed_money_the_cap_is_five():
    state = replace(started_run(1, STORE), money=50)
    _, entries = economy.interest(state, STORE)
    assert entries == [("Interest (on $50)", 5)]


def test_money_tree_raises_the_cap_to_twenty_and_supersedes_seed_money():
    state = replace(_owning(started_run(1, STORE), "seed_money", "money_tree"), money=120)
    assert vouchers.interest_cap(state) == 20
    _, entries = economy.interest(state, STORE)
    assert entries == [("Interest (on $120)", 20)]


# --- Telescope: the Celestial pack holds the most played hand's planet -----------------------


def test_most_played_hand_breaks_ties_toward_the_higher_hand():
    state = replace(
        started_run(1, STORE),
        hand_play_counts={HandType.PAIR: 2, HandType.FLUSH: 2, HandType.HIGH_CARD: 1},
    )
    assert vouchers.most_played_hand(state) is HandType.FLUSH


def test_telescope_puts_the_most_played_hands_planet_in_a_celestial_pack():
    state = _owning(started_run(1, STORE), "telescope")
    state = replace(state, hand_play_counts={HandType.PAIR: 3, HandType.FLUSH: 1})
    state = _shop_with_pack(state, "celestial_normal")
    state = packs.open_pack(state, STORE, 0)
    assert state.pack is not None
    assert any(c.kind == "planet" and c.item_id == "mercury" for c in state.pack.choices)
    assert state.pack.choices[0].item_id == "mercury"


def test_telescope_does_nothing_before_any_hand_is_played():
    state = _owning(started_run(1, STORE), "telescope")
    assert vouchers.telescope_planet(state, STORE) is None


def test_telescope_does_not_touch_arcana_packs():
    state = replace(
        _owning(started_run(1, STORE), "telescope"),
        hand_play_counts={HandType.PAIR: 3},
    )
    state = _shop_with_pack(state, "arcana_normal")
    state = packs.open_pack(state, STORE, 0)
    assert state.pack is not None
    assert all(c.kind != "planet" for c in state.pack.choices)


# --- Observatory: X1.5 per held planet for its hand ------------------------------------------


def test_observatory_multiplies_only_the_held_planets_hand():
    state = replace(_owning(started_run(1, STORE), "observatory"), consumables=("mercury",))
    assert vouchers.observatory_mult(state, STORE, HandType.PAIR) == 1.5
    assert vouchers.observatory_mult(state, STORE, HandType.FLUSH) == 1.0


def test_observatory_counts_each_held_planet_card():
    state = replace(
        _owning(started_run(1, STORE), "observatory"),
        consumables=("mercury", "mercury"),
    )
    assert vouchers.observatory_mult(state, STORE, HandType.PAIR) == pytest.approx(2.25)


def test_observatory_is_off_without_the_voucher():
    state = replace(started_run(1, STORE), consumables=("mercury",))
    assert vouchers.observatory_mult(state, STORE, HandType.PAIR) == 1.0


def test_observatory_scales_the_played_hand_in_the_engine():
    # A pair of 2s is 10 + 2 + 2 chips at mult 2, so 28 without Observatory and 42 with it.
    base = replace(started_run(1, STORE), consumables=("mercury",))
    base = replace(base, round=replace(base.round, hand=cards("2S", "2H", "9C", "KD")))
    plain = step(base, STORE, PlayCards((0, 1))).state
    boosted_state = _owning(base, "observatory")
    boosted_state = replace(
        boosted_state, round=replace(boosted_state.round, hand=cards("2S", "2H", "9C", "KD"))
    )
    boosted = step(boosted_state, STORE, PlayCards((0, 1))).state
    assert plain.round.chips_scored == 28
    assert boosted.round.chips_scored == 42


# --- Omen Globe: Arcana packs may hold Spectrals ------------------------------------------


def test_omen_globe_chance_is_zero_without_the_voucher():
    assert vouchers.spectral_replace_chance(started_run(1, STORE)) == 0.0


def test_omen_globe_puts_spectrals_into_arcana_packs():
    spectral_count = 0
    for seed in SEEDS:
        state = replace(_owning(started_run(seed, STORE), "omen_globe"), money=50)
        state = packs.open_pack(_shop_with_pack(state, "arcana_jumbo"), STORE, 0)
        assert state.pack is not None
        spectral_count += sum(1 for c in state.pack.choices if c.kind == "spectral")
        assert all(c.kind in ("tarot", "spectral") for c in state.pack.choices)
    assert spectral_count > 0

    plain = 0
    for seed in SEEDS:
        state = packs.open_pack(_shop_with_pack(started_run(seed, STORE), "arcana_jumbo"), STORE, 0)
        assert state.pack is not None
        plain += sum(1 for c in state.pack.choices if c.kind == "spectral")
    assert plain == 0


# --- Hone and Glow Up: edition odds (modifiers.py) ----------------------------------------


def _foil_count(state, draws=4000):
    count = 0
    for i in range(draws):
        edition, state = modifiers.roll_edition(state, f"hone_test_{i % 7}")
        count += edition == "foil"
    return count


def test_hone_and_glow_up_raise_the_foil_odds_in_order():
    base = started_run(1, STORE)
    plain = _foil_count(base)
    hone = _foil_count(_owning(base, "hone"))
    glow = _foil_count(_owning(base, "glow_up"))
    assert plain < hone < glow
    assert glow > 2 * plain


def test_glow_up_supersedes_hone_in_the_rates():
    state = _owning(started_run(1, STORE), "hone", "glow_up")
    assert modifiers._edition_rates(state) == (2.1, 5.6, 8.0)


# --- Hieroglyph and Petroglyph: ante and rounds -------------------------------------------


def test_hieroglyph_lowers_the_ante_and_the_hands_per_round():
    state = replace(started_run(1, STORE), ante=3, phase=Phase.SHOP)
    state = purchase_voucher(state, STORE, "hieroglyph")
    assert state.ante == 2
    assert state.rules.hands_per_round == 3
    assert "hieroglyph" in state.vouchers
    assert state.ante_boss is not None


def test_hieroglyph_at_ante_one_reaches_ante_zero_and_minus_one():
    """Wiki, Hieroglyph: ante 0 (and -1 with Petroglyph) is reachable; targets use row 0."""
    from balatro import blinds
    from balatro.enums import BlindKind

    state = replace(started_run(1, STORE), phase=Phase.SHOP)
    state = purchase_voucher(state, STORE, "hieroglyph")
    assert state.ante == 0
    assert state.rules.hands_per_round == 3
    lower = replace(state, ante=-1)
    for ante in (0, -1):
        assert blinds.target_chips(STORE, ante, BlindKind.SMALL, "white", None) == 100
    assert blinds.boss_pool(STORE, lower.ante) == blinds.boss_pool(STORE, 1)


def test_petroglyph_is_refused_until_unlocks_are_tracked():
    state = _owning(started_run(1, STORE), "hieroglyph")
    with pytest.raises(ValueError, match="locked"):
        purchase_voucher(state, STORE, "petroglyph")


def test_petroglyph_rule_is_minus_one_discard_and_minus_one_ante():
    change = vouchers._RULE_CHANGES["petroglyph"]
    assert change(started_run(1, STORE).rules).discards_per_round == 2
    assert "petroglyph" in vouchers._ANTE_LOWERING


# --- Ghost deck: Spectrals in the shop ----------------------------------------------------


def test_ghost_deck_adds_spectrals_to_the_shop():
    spectral = 0
    for seed in SEEDS:
        state = shop.generate_shop(started_run(seed, STORE, deck="ghost"), STORE)
        spectral += sum(1 for o in state.shop.offers if o is not None and o.kind == "spectral")
    assert spectral > 0


def test_base_deck_shop_has_no_spectrals():
    for seed in SEEDS:
        state = shop.generate_shop(started_run(seed, STORE), STORE)
        assert all(o is None or o.kind != "spectral" for o in state.shop.offers)


def test_ghost_deck_effect_is_registered():
    assert "deck.ghost_spectrals" in decks.IMPLEMENTED_EFFECTS


# --- Anaglyph deck: a Double Tag after each Boss Blind -------------------------------------


def test_anaglyph_gives_a_double_tag_when_a_boss_is_defeated():
    state = started_run(1, STORE, deck="anaglyph")
    state = decks.boss_defeated(state, STORE)
    assert state.tags == (decks.ANAGLYPH_TAG,)
    assert STORE.tags[decks.ANAGLYPH_TAG].effect == tags.DOUBLE


def test_other_decks_get_no_double_tag_from_a_boss():
    state = started_run(1, STORE, deck="red")
    assert decks.boss_defeated(state, STORE).tags == ()


def test_anaglyph_double_tag_copies_the_next_tag_gained():
    state = decks.boss_defeated(started_run(1, STORE, deck="anaglyph"), STORE)
    state = tags.gain_tag(state, STORE, "economy_tag")
    assert state.tags == ()  # the double is used up, and the copy is applied too


def test_anaglyph_effect_is_registered():
    assert "deck.anaglyph_tags" in decks.IMPLEMENTED_EFFECTS


# --- Stake stickers in the shop (Black, Orange, Gold) --------------------------------------


def _sticker_counts(stake):
    seen: dict[str, int] = {}
    for seed in SEEDS:
        state = started_run(seed, STORE, stake=stake)
        state = shop.generate_shop(state, STORE)
        for offer in state.shop.offers:
            if offer is not None and offer.kind == "joker":
                for sticker in offer.stickers:
                    seen[sticker] = seen.get(sticker, 0) + 1
    return seen


@pytest.mark.parametrize(
    ("stake", "expected"),
    [
        ("white", set()),
        ("black", {"eternal"}),
        ("orange", {"eternal", "perishable"}),
        ("gold", {"eternal", "perishable", "rental"}),
    ],
)
def test_stake_unlocks_its_stickers_in_the_shop(stake, expected):
    assert set(_sticker_counts(stake)) == expected


def test_a_bought_sticker_joker_keeps_its_stickers():
    # Stickered offers are generated (above), but no stickered joker has code yet, so a random
    # offer cannot be bought. A hand-made implemented offer checks the purchase path.
    state = replace(started_run(1, STORE, stake="black"), money=200, phase=Phase.SHOP)
    offer = Offer(
        "joker",
        "joker",
        modifiers.list_price(STORE, "joker", "base", ("eternal",)),
        True,
        stickers=("eternal",),
    )
    state = replace(state, shop=ShopState((offer,), reroll_cost=5))
    bought = shop.buy(state, STORE, 0)
    assert bought.jokers[-1].stickers == ("eternal",)
