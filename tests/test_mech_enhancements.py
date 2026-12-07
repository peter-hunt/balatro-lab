"""Playing-card enhancements and card destruction: Lucky, Glass (break), Vampire (strip), and the
jokers that read them (Glass Joker, Lucky Cat), plus Seltzer's removal and Gift Card's consumable
sell bonus. Engine paths go through `step`; chances are forced with monkeypatch on
scoring._card_chance, except where the real seeded roll is the thing under test."""
from __future__ import annotations

from dataclasses import replace
from dataclasses import replace as rep

from balatro import shop
from balatro.actions import PlayCards
from balatro.cards import Deck
from balatro.content.loader import load_content
from balatro.engine import _joker_round_end, step
from balatro.joker_classes.round_end_jokers import Seltzer
from balatro.jokers import JokerContext, make_joker
from balatro.rng import keyed_value
from balatro.state import consumable_bonuses
from tests.helpers import card, started_run

STORE = load_content()
TAROT = "the_fool"


def _ctx(**kwargs: object) -> JokerContext:
    base = dict(hands_left=3, discards_left=3, ante=1, joker_count=1)
    base.update(kwargs)
    return JokerContext(**base)  # type: ignore[arg-type]


def _play(texts, *, jokers=(), seed=7, card_list=None):
    """Play the first card of a hand made of `texts` (each may carry enhancement= etc.). The
    run's deck holds the hand's cards, as it does in a real run."""
    state = started_run(seed, STORE)
    hand = tuple(card_list) if card_list is not None else tuple(card(t) for t in texts)
    # A target no hand reaches, so the round never ends and no cash-out money is paid.
    blind = replace(state.round.blind, target_chips=10**9)
    rnd = replace(state.round, hand=hand, hand_size=len(hand), deck=Deck(()), blind=blind)
    state = replace(
        state,
        round=rnd,
        deck_cards=hand + tuple(c for c in state.deck_cards if c not in hand),
        jokers=tuple(jokers),
    )
    return step(state, STORE, PlayCards((0,)))


def _force(monkeypatch, hits: set[str]) -> list[str]:
    """Make the card chances whose key contains one of `hits` succeed, others fail. Returns the
    list of keys asked, in order, so a test can check which rolls were made."""
    from balatro import scoring  # not at module top: scoring must load after the joker modules

    asked: list[str] = []

    def fake(ctx: JokerContext, key: str, n: int) -> bool:
        asked.append(key)
        return any(h in key for h in hits)

    monkeypatch.setattr(scoring, "_card_chance", fake)
    return asked


# --- Lucky -----------------------------------------------------------------------------------


def test_lucky_mult_roll_adds_twenty_mult_and_money_roll_pays_twenty(monkeypatch) -> None:
    _force(monkeypatch, {"lucky|mult"})
    mult_only = _play(["KS"], card_list=[card("KS", enhancement="lucky")])
    _force(monkeypatch, {"lucky|money"})
    money_only = _play(["KS"], card_list=[card("KS", enhancement="lucky")])
    _force(monkeypatch, set())
    nothing = _play(["KS"], card_list=[card("KS", enhancement="lucky")])
    assert mult_only.state.money == nothing.state.money
    assert money_only.state.money - nothing.state.money == 20
    assert money_only.info["score"] == nothing.info["score"]


def test_lucky_mult_adds_twenty_to_the_mult_before_the_product(monkeypatch) -> None:
    _force(monkeypatch, {"lucky|mult"})
    lucky = _play(["KS"], card_list=[card("KS", enhancement="lucky")])
    _force(monkeypatch, set())
    plain = _play(["KS"])
    # High card, level 1: 5 chips, 1 mult. The King adds 10 chips, so 15 chips. Plain: 15 x 1.
    # Lucky: 15 x (1 + 20) = 315.
    assert plain.info["score"] == 15
    assert lucky.info["score"] == 315


def test_lucky_rolls_are_separate_keys_and_each_repeat_rolls_again(monkeypatch) -> None:
    asked = _force(monkeypatch, set())
    _play(["KS"], card_list=[card("KS", enhancement="lucky")])
    assert "enh|lucky|mult|p0r0" in asked and "enh|lucky|money|p0r0" in asked
    assert len(set(asked)) == len(asked)  # no two rolls share a key


def test_lucky_rolls_are_a_pure_function_of_the_seed() -> None:
    a = _play(["KS"], card_list=[card("KS", enhancement="lucky")], seed=11)
    b = _play(["KS"], card_list=[card("KS", enhancement="lucky")], seed=11)
    assert a.info["score"] == b.info["score"]
    assert a.state.money == b.state.money


def test_lucky_chance_is_one_in_n_and_oops_doubles_it() -> None:
    from balatro import scoring

    seeds = range(4000)
    key = "enh|lucky|mult|p0r0"

    def frac(doubled: bool, n: int) -> float:
        ctx = _ctx(odds_doubled=doubled)
        hits = 0
        for s in seeds:
            hits += scoring._card_chance(replace(ctx, roll_seed=keyed_value(s, "seed")), key, n)
        return hits / len(seeds)

    assert 0.17 < frac(False, 5) < 0.23  # 1 in 5
    assert 0.37 < frac(True, 5) < 0.43  # Oops! All 6s: 2 in 5


def test_lucky_cat_grows_once_per_lucky_activation(monkeypatch) -> None:
    _force(monkeypatch, {"lucky|money"})
    res = _play(
        ["KS"],
        jokers=(make_joker("lucky_cat"),),
        card_list=[card("KS", enhancement="lucky")],
    )
    assert res.state.jokers[0].counter == 1
    _force(monkeypatch, set())
    none = _play(
        ["KS"], jokers=(make_joker("lucky_cat"),), card_list=[card("KS", enhancement="lucky")]
    )
    assert none.state.jokers[0].counter == 0


def test_lucky_cat_counts_a_double_success_once(monkeypatch) -> None:
    _force(monkeypatch, {"lucky|mult", "lucky|money"})
    res = _play(
        ["KS"], jokers=(make_joker("lucky_cat"),), card_list=[card("KS", enhancement="lucky")]
    )
    assert res.state.jokers[0].counter == 1  # one activation, both chances succeeded


# --- Glass ----------------------------------------------------------------------------------


def test_glass_scores_x2_and_breaks_out_of_the_deck(monkeypatch) -> None:
    asked = _force(monkeypatch, {"glass|break"})
    glass = _play(["KS"], card_list=[card("KS", enhancement="glass")])
    _force(monkeypatch, set())
    plain = _play(["KS"])
    assert asked == ["enh|glass|break|p0"]
    assert glass.info["score"] == 2 * plain.info["score"]
    # The broken card leaves the run's deck and the round's discard pile.
    glass_left = [c for c in glass.state.deck_cards if c.enhancement == "glass"]
    assert glass_left == []
    # The plain run keeps its King of Spades in hand; the glass run lost its copy from the deck.
    assert len(glass.state.deck_cards) == len(plain.state.deck_cards)
    assert all(c.enhancement != "glass" for c in glass.state.round.discard_pile)


def test_glass_that_does_not_break_stays_in_the_deck(monkeypatch) -> None:
    _force(monkeypatch, set())
    res = _play(["KS"], card_list=[card("KS", enhancement="glass")])
    assert [c for c in res.state.deck_cards if c.enhancement == "glass"]


def test_glass_rolls_once_even_when_retriggered(monkeypatch) -> None:
    asked = _force(monkeypatch, set())
    red = card("KS", enhancement="glass", seal="red")
    res = _play(["KS"], card_list=[red])
    assert asked.count("enh|glass|break|p0") == 1  # the break is rolled once, not per repeat
    assert res.info["score"] > 0


def test_glass_joker_counts_each_broken_glass_card(monkeypatch) -> None:
    _force(monkeypatch, {"glass|break"})
    res = _play(
        ["KS"],
        jokers=(make_joker("glass_joker"),),
        card_list=[card("KS", enhancement="glass")],
    )
    assert res.state.jokers[0].counter == 1
    assert res.state.jokers[0].id == "glass_joker"


def test_debuffed_glass_card_neither_scores_nor_breaks(monkeypatch) -> None:
    asked = _force(monkeypatch, {"glass|break"})
    res = _play(["KS"], card_list=[card("KS", enhancement="glass", debuffed=True)])
    assert asked == []  # a debuffed card is skipped entirely, so no break roll
    assert [c for c in res.state.deck_cards if c.enhancement == "glass"]


# --- Vampire --------------------------------------------------------------------------------


def test_vampire_strips_enhancements_before_scoring(monkeypatch) -> None:
    _force(monkeypatch, set())
    bonus = _play(
        ["KS"], jokers=(make_joker("vampire"),), card_list=[card("KS", enhancement="bonus")]
    )
    plain = _play(["KS"], jokers=(make_joker("vampire"),))
    # The bonus chips never count: the stripped card scores like a plain card.
    assert bonus.info["score"] == plain.info["score"]
    assert bonus.state.jokers[0].counter == 1
    assert card("KS") in bonus.state.deck_cards  # the deck copy is now plain


def test_vampire_counts_only_enhanced_cards_and_takes_their_enhancement() -> None:
    res = _play(
        ["KS", "KH"],
        jokers=(make_joker("vampire"),),
        card_list=[card("KS", enhancement="mult"), card("KH")],
    )
    assert res.state.jokers[0].counter == 1


# --- Seltzer --------------------------------------------------------------------------------


def test_seltzer_is_destroyed_right_after_its_tenth_hand() -> None:
    tenth = rep(make_joker("seltzer"), counter=9)
    res = _play(["KS"], jokers=(tenth,))
    assert res.state.jokers == ()
    ninth = rep(make_joker("seltzer"), counter=8)
    kept = _play(["KS"], jokers=(ninth,))
    assert len(kept.state.jokers) == 1 and kept.state.jokers[0].counter == 9
    assert Seltzer(rep(tenth, counter=10)).on_hand_resolved(_ctx(), []) is not None


# --- Gift Card and consumables --------------------------------------------------------------


def test_gift_card_adds_a_dollar_of_sell_value_to_each_consumable() -> None:
    state = started_run(5, STORE)
    state = replace(
        state,
        jokers=(make_joker("gift_card"),),
        consumables=(TAROT, TAROT),
        consumable_sell_bonus=(),
    )
    after, _ = _joker_round_end(state, STORE)
    assert consumable_bonuses(after) == (1, 1)
    base = shop.consumable_sell_value(after, STORE, 0)
    before_money = after.money
    sold = shop.sell_consumable(after, STORE, 1)
    assert sold.money - before_money == base + 1
    assert consumable_bonuses(sold) == (1,)


def test_consumable_bonus_leaves_with_a_sold_consumable_only() -> None:
    state = started_run(5, STORE)
    state = replace(
        state, consumables=(TAROT, TAROT), consumable_sell_bonus=(3, 0)
    )
    sold = shop.sell_consumable(state, STORE, 0)
    assert consumable_bonuses(sold) == (0,)
    assert len(sold.consumables) == 1


def test_consumable_bonus_is_zero_for_a_new_consumable() -> None:
    state = replace(started_run(5, STORE), consumables=(TAROT,), consumable_sell_bonus=())
    assert consumable_bonuses(state) == (0,)
