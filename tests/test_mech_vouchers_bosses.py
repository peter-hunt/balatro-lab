"""Mechanics pass D: Blank, Illusion, Magic Trick, Liquidation, Petroglyph, and the bosses Verdant
Leaf and Cerulean Bell. The wiki is the source for each rule; engine choices where it is silent
are in docs/mechanism_questions.md. Each test builds its state by hand."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro import bosses, shop, vouchers
from balatro.actions import PlayCards, SellJoker
from balatro.content.loader import load_content
from balatro.engine import legal_actions, step
from balatro.enums import Phase
from balatro.jokers import make_joker
from balatro.rng import RngState
from balatro.state import Offer, ShopState
from tests.helpers import card, started_run

STORE = load_content()


def with_hand(state, texts: list[str], boss: str | None = None):
    """The playing state with its hand set to `texts` (no boss debuffs applied yet)."""
    rnd = state.round
    assert rnd is not None
    hand = tuple(card(t) for t in texts)
    rnd = replace(rnd, hand=hand, blind=replace(rnd.blind, boss_id=boss), hand_size=len(hand))
    return replace(state, round=rnd)


def boss_hand(boss: str, texts=("AH", "KH", "QH", "JH", "10H", "2C", "3C", "4C")):
    """A playing state for `boss`, with its deal applied (debuffs as the engine sets them)."""
    state = with_hand(started_run(42, STORE), list(texts), boss=boss)
    assert state.round is not None
    dealt, state = bosses.deal(state, state.round.hand, first_hand=True, after_play=False)
    assert state.round is not None
    return replace(state, round=replace(state.round, hand=dealt))


def shop_with(state, offer: Offer):
    """The state in the shop with a single offer in slot 0."""
    return replace(state, phase=Phase.SHOP, money=20, shop=ShopState((offer,), reroll_cost=5))


# --- Blank --------------------------------------------------------------------------------


def test_blank_does_nothing_and_can_be_bought_again():
    state = replace(started_run(42, STORE), money=50)
    rules_before = state.rules
    once = vouchers.purchase_voucher(state, STORE, "blank")
    twice = vouchers.purchase_voucher(once, STORE, "blank")
    assert once.rules == rules_before and twice.rules == rules_before
    assert "blank" in twice.vouchers
    assert shop.can_buy(state, Offer("voucher", "blank", 10))
    assert shop.can_buy(once, Offer("voucher", "blank", 10))


# --- Magic Trick and Illusion -------------------------------------------------------------


def test_magic_trick_offers_playing_cards_only_once_owned():
    state = started_run(42, STORE)
    assert all(k != "playing_card" for k, _ in shop._card_weights(state, STORE))
    owned = replace(state, vouchers=state.vouchers | {"magic_trick"})
    weights = dict(shop._card_weights(owned, STORE))
    assert weights["playing_card"] == float(STORE.shop.tarot_weight)


def test_magic_trick_card_costs_one_dollar_and_joins_the_deck():
    base = started_run(42, STORE)
    state = replace(base, vouchers=base.vouchers | {"magic_trick"})
    offer = Offer("playing_card", "playing_card", shop.MAGIC_TRICK_COST, card=card("AS"))
    state = shop_with(state, offer)
    assert shop.offer_price(state, offer) == 1
    assert shop.can_buy(state, offer)
    before = len(state.deck_cards)
    bought = shop.buy(state, STORE, 0)
    assert bought.money == state.money - 1
    assert len(bought.deck_cards) == before + 1
    assert bought.deck_cards[-1] == card("AS")
    assert bought.shop is not None and bought.shop.offers[0] is None


def test_magic_trick_card_is_plain_without_illusion():
    state = started_run(42, STORE)
    for seed in range(200):
        rolled, _ = shop._roll_shop_card(replace(state, rng=RngState.from_seed(seed)), STORE, "k")
        assert rolled.enhancement is None and rolled.edition is None and rolled.seal is None


def test_illusion_adds_enhancements_and_editions_but_never_seals():
    state = started_run(42, STORE)
    illusion = replace(state, vouchers=state.vouchers | {"illusion"})
    enhanced = edition = 0
    for seed in range(300):
        rolled, _ = shop._roll_shop_card(
            replace(illusion, rng=RngState.from_seed(seed)), STORE, "k"
        )
        assert rolled.seal is None  # the v1.0.1o seal bug (wiki, Illusion)
        enhanced += rolled.enhancement is not None
        edition += rolled.edition is not None
    assert enhanced > 0 and edition > 0
    assert enhanced / 300 == pytest.approx(0.4, abs=0.1)  # wiki: about 40%
    assert edition / 300 == pytest.approx(0.2, abs=0.1)  # wiki: about 20%


def test_illusion_is_refused_until_its_unlock_is_tracked():
    state = replace(started_run(42, STORE), vouchers=frozenset({"magic_trick"}))
    with pytest.raises(ValueError, match="locked"):
        vouchers.purchase_voucher(state, STORE, "illusion")


# --- Liquidation --------------------------------------------------------------------------


def test_liquidation_halves_the_sell_value_of_owned_jokers():
    base = started_run(42, STORE)
    # Greedy Joker costs $5: sold for $2 normally. Liquidation prices it at 2.5 -> 2, sold for $1.
    joker = make_joker("greedy_joker")
    plain = replace(base, jokers=(joker,))
    liquid = replace(plain, vouchers=plain.vouchers | {"liquidation"})
    assert shop.sell_value(plain, STORE, 0) == 2
    assert shop.sell_value(liquid, STORE, 0) == 1
    # A Tarot costs $3: sold for $1 normally, and still $1 with Liquidation (1.5 -> 1, at least $1).
    tarot = next(tid for tid in STORE.tarots)
    with_tarot = replace(liquid, consumables=(tarot,))
    assert shop.consumable_sell_value(with_tarot, STORE, 0) == 1


def test_liquidation_is_refused_without_clearance_sale_and_unlock():
    state = replace(started_run(42, STORE), vouchers=frozenset({"clearance_sale"}))
    with pytest.raises(ValueError, match="locked"):
        vouchers.purchase_voucher(state, STORE, "liquidation")


# --- Petroglyph ---------------------------------------------------------------------------


def test_petroglyph_needs_hieroglyph_first():
    state = started_run(42, STORE)
    with pytest.raises(ValueError, match="needs hieroglyph first"):
        vouchers.purchase_voucher(state, STORE, "petroglyph")


def test_petroglyph_stays_locked_with_hieroglyph_because_unlock_is_untracked():
    state = replace(started_run(42, STORE), vouchers=frozenset({"hieroglyph"}))
    with pytest.raises(ValueError, match="locked"):
        vouchers.purchase_voucher(state, STORE, "petroglyph")


# --- Verdant Leaf -------------------------------------------------------------------------


def test_verdant_leaf_debuffs_every_card_in_hand():
    state = boss_hand("verdant_leaf")
    assert state.round is not None
    assert all(c.debuffed for c in state.round.hand)


def test_verdant_leaf_drawn_cards_are_debuffed_until_a_sale():
    state = boss_hand("verdant_leaf")
    drawn, _ = bosses.deal(state, (card("9D"),), first_hand=False, after_play=False)
    assert drawn[0].debuffed
    cleared = bosses.joker_sold(state)
    assert cleared.round is not None and cleared.round.verdant_cleared
    assert not any(c.debuffed for c in cleared.round.hand)
    later, _ = bosses.deal(cleared, (card("9D"),), first_hand=False, after_play=False)
    assert not later[0].debuffed


def test_verdant_leaf_offers_a_joker_sale_during_the_blind_until_cleared():
    state = boss_hand("verdant_leaf")
    state = replace(state, jokers=(make_joker("joker"),))
    assert SellJoker(0) in legal_actions(state, STORE)
    result = step(state, STORE, SellJoker(0)).state
    assert result.phase is Phase.PLAYING
    assert result.jokers == ()
    assert result.round is not None and result.round.verdant_cleared
    assert not any(c.debuffed for c in result.round.hand)
    assert SellJoker(0) not in legal_actions(replace(result, jokers=(make_joker("joker"),)), STORE)


def test_verdant_leaf_refuses_sale_of_eternal_joker_during_blind():
    state = boss_hand("verdant_leaf")
    state = replace(state, jokers=(make_joker("joker", stickers=("eternal",)),))
    assert not any(isinstance(a, SellJoker) for a in legal_actions(state, STORE))


def test_other_bosses_do_not_offer_sales_during_the_blind():
    state = replace(boss_hand("the_club"), jokers=(make_joker("joker"),))
    assert not any(isinstance(a, SellJoker) for a in legal_actions(state, STORE))


# --- Cerulean Bell ------------------------------------------------------------------------


def _bell_state(seed: int = 42):
    texts = ["AH", "KH", "QH", "JH", "10H", "2C"]
    state = with_hand(started_run(seed, STORE), texts, "cerulean_bell")
    return bosses.ensure_forced(state)


def test_cerulean_bell_picks_a_card_of_the_hand():
    state = _bell_state()
    assert state.round is not None and state.round.forced_card is not None
    assert bosses.forced_index(state) is not None
    assert bosses.ensure_forced(state) == state  # nothing to do while it is in hand


def test_cerulean_bell_every_play_and_discard_holds_the_forced_card():
    state = _bell_state()
    index = bosses.forced_index(state)
    assert index is not None
    actions = legal_actions(state, STORE)
    plays = [a for a in actions if isinstance(a, PlayCards)]
    assert plays and all(index in a.indices for a in plays)
    discards = [a for a in actions if type(a).__name__ == "Discard"]
    assert discards and all(index in a.indices for a in discards)  # type: ignore[attr-defined]


def test_cerulean_bell_play_without_the_forced_card_is_illegal():
    state = _bell_state()
    index = bosses.forced_index(state)
    assert index is not None
    other = next(i for i in range(6) if i != index)
    with pytest.raises(ValueError):
        step(state, STORE, PlayCards((other,)))


def test_cerulean_bell_picks_a_new_forced_card_after_it_is_played():
    state = _bell_state()
    index = bosses.forced_index(state)
    assert index is not None
    played = step(state, STORE, PlayCards((index,))).state
    assert played.round is not None
    assert played.round.forced_card is not None
    assert bosses.forced_index(played) is not None  # a card of the new hand is forced


def test_cerulean_bell_discarding_the_forced_card_forces_another():
    from balatro.actions import Discard

    state = _bell_state()
    index = bosses.forced_index(state)
    assert index is not None
    after = step(state, STORE, Discard((index,))).state
    assert after.round is not None
    assert bosses.forced_index(after) is not None


def test_cerulean_bell_forced_choice_uses_its_own_stream():
    # Same seed, same hand: the forced index is fixed (the stream is seeded by the run).
    assert bosses.forced_index(_bell_state(7)) == bosses.forced_index(_bell_state(7))


def test_cerulean_bell_is_implemented():
    assert "cerulean_bell" not in bosses.NOT_IMPLEMENTED_BOSSES
    assert "verdant_leaf" not in bosses.NOT_IMPLEMENTED_BOSSES



# --- Matador (wiki: Matador page) and Hieroglyph (wiki: Hieroglyph page) -------------------


def test_matador_pays_on_a_void_play_of_the_psychic():
    # The Psychic forbids any hand that is not 5 cards: a 4-card play is void, and Matador pays.
    state = boss_hand("the_psychic", texts=("AH", "KH", "QH", "JH", "10H", "2C"))
    state = replace(state, jokers=(make_joker("matador"),))
    result = step(state, STORE, PlayCards((0, 1, 2, 3)))
    assert result.info["void"] is True
    assert result.state.money == state.money + 8


def test_void_play_without_matador_pays_nothing():
    state = boss_hand("the_psychic", texts=("AH", "KH", "QH", "JH", "10H", "2C"))
    state = replace(state, jokers=(make_joker("joker"),))
    result = step(state, STORE, PlayCards((0, 1, 2, 3)))
    assert result.state.money == state.money


def test_the_arm_triggers_matador_only_when_the_level_can_drop():
    from dataclasses import replace as dreplace

    from balatro.enums import HandType

    state = boss_hand("the_arm", texts=("AH", "AS", "2C", "3D", "4H"))
    pair = bosses.matador_triggered(state, STORE, state.round.hand[:2], HandType.PAIR)
    assert pair is False  # level 1: the Arm cannot lower it (wiki, Matador)
    levels = dict(state.hand_levels)
    levels[HandType.PAIR] = dreplace(levels[HandType.PAIR], level=2)
    raised = replace(state, hand_levels=levels)
    assert bosses.matador_triggered(raised, STORE, state.round.hand[:2], HandType.PAIR) is True


def test_hieroglyph_does_not_redraw_the_boss():
    state = replace(started_run(1, STORE), phase=Phase.SHOP, ante=3)
    boss = state.ante_boss
    counts = dict(state.boss_counts)
    bought = vouchers.purchase_voucher(state, STORE, "hieroglyph")
    assert bought.ante == 2
    assert bought.ante_boss == boss
    assert bought.boss_counts == counts


def test_verdant_leaf_does_not_debuff_the_marble_joker_stone_card():
    """Wiki, Verdant Leaf: the card Marble Joker adds this blind is not debuffed."""
    from balatro.actions import SelectBlind
    from balatro.enums import BlindKind
    from balatro.run_setup import new_run

    run = replace(new_run(5, STORE), jokers=(make_joker("marble_joker"),))
    run = replace(run, ante_boss="verdant_leaf", next_blind=BlindKind.BOSS)
    after = step(run, STORE, SelectBlind()).state
    assert after.round is not None
    stone = after.round.verdant_exempt
    assert len(stone) == 1 and stone[0].is_stone()
    dealt, _ = bosses.deal(after, stone, first_hand=False, after_play=False)
    assert not dealt[0].debuffed
    other, _ = bosses.deal(after, (card("9D"),), first_hand=False, after_play=False)
    assert other[0].debuffed


def _pillar_state(marked: list[str], texts: list[str]):
    state = with_hand(started_run(42, STORE), texts, boss="the_pillar")
    return replace(state, ante_played=tuple(card(t) for t in marked))


def test_pillar_mark_survives_a_rank_suit_edition_or_seal_change_but_not_an_enhancement():
    from balatro import consumables

    state = _pillar_state(["KH"], ["KH", "2C"])
    moved = consumables._set_hand(state, {0: replace(card("KH"), edition="foil", seal="red")})
    assert moved.ante_played == (replace(card("KH"), edition="foil", seal="red"),)
    enhanced = consumables._set_hand(state, {0: replace(card("KH"), enhancement="bonus")})
    assert enhanced.ante_played == ()


def test_death_copies_the_pillar_mark_in_both_directions():
    from balatro import consumables

    marked = _pillar_state(["KH"], ["2C", "KH"])
    after = consumables._death(marked, (0, 1))  # 2C becomes KH: marked
    assert after.round is not None
    assert after.round.hand[0].debuffed is False  # the engine only derives it on the next deal
    assert card("KH") in after.ante_played and len(after.ante_played) == 2
    cleared = consumables._death(_pillar_state(["2C"], ["2C", "KH"]), (0, 1))
    assert cleared.ante_played == ()  # a marked card converted into an unmarked one loses it
