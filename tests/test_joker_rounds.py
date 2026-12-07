"""Tests for round_end_jokers.py: discard and round-end jokers (family 5)
and retriggers (family 6).

Unit tests call the hooks with a JokerContext. Integration tests go through score_hand, fire,
the round-end stage (engine._joker_round_end), and step (discards, plays, blind select)."""
from __future__ import annotations

from dataclasses import replace

from balatro import economy
from balatro.actions import Discard, PlayCards, SelectBlind
from balatro.bosses import matador_triggered
from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import _joker_round_end, apply_fire, initial_hand_levels, new_run, step
from balatro.enums import HandType, Rank
from balatro.hands import evaluate
from balatro.joker_classes.round_end_jokers import (
    BurntJoker,
    FacelessJoker,
    MailInRebate,
    Matador,
    Seltzer,
    ToDoList,
    TradingCard,
)
from balatro.jokers import (
    Effect,
    JokerBase,
    JokerContext,
    JokerInstance,
    bind_jokers,
    fire,
    make_joker,
    sell_values,
)
from balatro.scoring import ScoreBreakdown, score_hand
from tests.helpers import card, cards, started_run

STORE = load_content()


def ctx(**kwargs: object) -> JokerContext:
    base: dict[str, object] = {"hands_left": 0, "discards_left": 0, "ante": 1, "joker_count": 0}
    base.update(kwargs)
    return JokerContext(**base)  # type: ignore[arg-type]


def _instance(joker: str | JokerInstance) -> JokerInstance:
    return joker if isinstance(joker, JokerInstance) else make_joker(joker)


def score(
    played: list[str] | list[Card],
    jokers: tuple[str | JokerInstance, ...] = (),
    *,
    final: bool = False,
    held: list[str] | list[Card] = (),  # type: ignore[assignment]
    boss_triggered: bool = False,
    round_hand: HandType | None = None,
) -> ScoreBreakdown:
    """Score one hand with the given jokers, the way the engine does."""
    played_cards = [card(t) if isinstance(t, str) else t for t in played]
    held_cards = [card(t) if isinstance(t, str) else t for t in held]
    hand = evaluate(played_cards)
    instances = [_instance(j) for j in jokers]
    context = ctx(
        joker_count=len(instances),
        hand_type=hand.hand_type,
        is_final_hand=final,
        boss_triggered=boss_triggered,
        round_hand=round_hand,
    )
    return score_hand(
        played_cards,
        hand,
        initial_hand_levels(STORE),
        bind_jokers(instances, STORE),
        context,
        STORE,
        held=held_cards,
    )


def repeats(breakdown: ScoreBreakdown, prefix: str, contains: str = "") -> int:
    """How many times a card or held activation repeated (its retrigger steps)."""
    return sum(
        1
        for step_ in breakdown.steps
        if step_.source.startswith("retrigger")
        and step_.source.endswith(":repeat")
        and prefix in step_.source
        and contains in step_.source
    )


def run_with(*joker_ids: str, hand: list[str] | None = None, seed: int = 1):  # type: ignore[no-untyped-def]
    """A run in its first blind with these jokers owned. `hand` replaces the dealt hand."""
    state = started_run(seed, STORE)
    state = replace(state, jokers=tuple(make_joker(j) for j in joker_ids))
    if hand is not None:
        state = replace(state, round=replace(state.round, hand=tuple(cards(*hand))))  # type: ignore[arg-type]
    return state


def round_end(state):  # type: ignore[no-untyped-def]
    """The round-end joker stage alone (the cash-out's joker row)."""
    return _joker_round_end(state, STORE)


# --- family 5: discard hooks ----------------------------------------------------------------


def test_faceless_pays_for_three_face_cards_discarded_together() -> None:
    assert FacelessJoker().on_discard(ctx(), cards("KS", "QH", "JD")) == Effect(money=5)
    assert FacelessJoker().on_discard(ctx(), cards("KS", "QH", "2D")) is None


def test_faceless_ignores_debuffed_faces_and_counts_pareidolia() -> None:
    debuffed = [card("KS"), card("QH"), replace(card("JD"), debuffed=True)]
    assert FacelessJoker().on_discard(ctx(), debuffed) is None
    plain = cards("2S", "3H", "4D")
    assert FacelessJoker().on_discard(ctx(pareidolia=True), plain) == Effect(money=5)


def test_trading_card_destroys_a_lone_first_discard() -> None:
    lone = cards("2C")
    effect = TradingCard().on_discard(ctx(discards_used=1), lone)
    assert effect == Effect(money=3, destroy_cards=tuple(lone))


def test_trading_card_needs_first_discard_and_one_card() -> None:
    assert TradingCard().on_discard(ctx(discards_used=2), cards("2C")) is None
    assert TradingCard().on_discard(ctx(discards_used=1), cards("2C", "3C")) is None


def test_trading_card_triggers_on_every_hook_discard_of_one_card() -> None:
    """The Hook's discard does not use a discard, so it triggers every time (wiki: Trading_Card)."""
    forced = ctx(discards_used=0, forced_discard=True)
    assert TradingCard().on_discard(forced, cards("2C")) is not None
    assert TradingCard().on_discard(forced, cards("2C", "3C")) is None


def test_burnt_joker_upgrades_first_discards_hand_type() -> None:
    effect = BurntJoker().on_discard(ctx(discards_used=1), cards("KS", "KH"))
    assert effect == Effect(upgrade_hand=HandType.PAIR)
    assert BurntJoker().on_discard(ctx(discards_used=2), cards("KS", "KH")) is None


def test_mail_in_rebate_pays_per_matching_card() -> None:
    discarded = cards("KS", "KH", "2C")
    assert MailInRebate().on_discard(ctx(round_rank=Rank.KING), discarded) == Effect(money=10)
    assert MailInRebate().on_discard(ctx(round_rank=None), discarded) is None
    assert MailInRebate().on_discard(ctx(round_rank=Rank.ACE), discarded) is None


def test_delayed_gratification_pays_per_unused_discard() -> None:
    state = run_with("delayed_gratification")
    state = replace(state, round=replace(state.round, discards_left=3, discards_used=0))
    before = state.money
    after, entries = round_end(state)
    assert after.money == before + 6
    assert entries and entries[0][1] == 6


def test_delayed_gratification_pays_nothing_once_a_discard_is_used() -> None:
    state = run_with("delayed_gratification")
    state = replace(state, round=replace(state.round, discards_left=2, discards_used=1))
    after, _ = round_end(state)
    assert after.money == state.money


# --- family 5: round end, money and sell value ----------------------------------------------


def test_golden_joker_pays_four_at_round_end() -> None:
    state = run_with("golden_joker")
    after, entries = round_end(state)
    assert after.money == state.money + 4
    assert [amount for _, amount in entries] == [4]


def test_cloud_9_pays_one_per_nine_in_the_full_deck() -> None:
    state = run_with("cloud_9")  # the standard deck has four 9s
    after, _ = round_end(state)
    assert after.money == state.money + 4


def test_egg_gains_sell_value_each_round() -> None:
    state = run_with("egg")
    after, _ = round_end(state)
    assert after.jokers[0].sell_bonus == 3
    # Egg costs $4, so it sells for $2 plus its bonus.
    assert sell_values(after.jokers, STORE) == (2 + 3,)


def test_gift_card_adds_sell_value_to_every_joker() -> None:
    state = run_with("egg", "gift_card")
    after, _ = round_end(state)
    egg, gift = after.jokers
    assert egg.sell_bonus == 3 + 1  # its own gain, then Gift Card's
    assert gift.sell_bonus == 1


def test_rocket_pays_more_after_each_boss_defeated() -> None:
    state = run_with("rocket")
    after, _ = round_end(state)
    assert after.money == state.money + 1
    result = fire(state.jokers, STORE, lambda j: j.on_boss_defeated(ctx()))
    state = apply_fire(state, STORE, result)
    assert state.jokers[0].counter == 1
    after, _ = round_end(state)
    assert after.money == state.money + 3


def test_round_end_jokers_pay_the_cash_out_row_for_each() -> None:
    state = run_with("golden_joker", "rocket")
    _, entries = round_end(state)
    assert sorted(amount for _, amount in entries) == [1, 4]


# --- family 5: on played and on scored money -------------------------------------------------


def test_to_do_list_pays_when_the_played_hand_matches() -> None:
    hit = ToDoList().on_hand_played(ctx(hand_type=HandType.PAIR, round_hand=HandType.PAIR), [], [])
    miss = ToDoList().on_hand_played(
        ctx(hand_type=HandType.PAIR, round_hand=HandType.FLUSH), [], []
    )
    assert hit == Effect(money=4)
    assert miss is None


def test_matador_pays_when_the_boss_ability_triggered() -> None:
    assert Matador().on_hand_played(ctx(boss_triggered=True), [], []) == Effect(money=8)
    assert Matador().on_hand_played(ctx(boss_triggered=False), [], []) is None


def test_golden_ticket_pays_for_each_played_gold_card() -> None:
    gold = card("5S", enhancement="gold")
    assert score([gold, card("5H")], ("golden_ticket",)).money == 4  # both score (a pair)
    assert score(["5S", "5H"], ("golden_ticket",)).money == 0


def test_rough_gem_pays_per_diamond_and_wild_counts_as_every_suit() -> None:
    assert score(["2D", "2S"], ("rough_gem",)).money == 1
    wild = card("2S", enhancement="wild")
    assert score([wild, "2C"], ("rough_gem",)).money == 1


def test_to_the_moon_adds_interest_per_live_copy() -> None:
    state = replace(run_with(), money=20, jokers=(make_joker("to_the_moon"),))
    after, _ = economy.interest(state, STORE)
    assert after.money == 20 + 4 * 2  # base $4 plus To the Moon's $4


def test_debuffed_to_the_moon_adds_no_interest() -> None:
    perished = JokerInstance(id="to_the_moon", stickers=("perishable",), perish_rounds=99)
    state = replace(run_with(), money=20, jokers=(perished,))
    after, _ = economy.interest(state, STORE)
    assert after.money == 20 + 4


# --- family 5: Matador's trigger (bosses.matador_triggered) ---------------------------------


def boss_state(boss: str | None, *, ox_hand: HandType | None = None):  # type: ignore[no-untyped-def]
    state = started_run(1, STORE)
    assert state.round is not None
    blind = replace(state.round.blind, boss_id=boss)
    return replace(state, round=replace(state.round, blind=blind), ox_hand=ox_hand)


def test_matador_trigger_follows_the_boss_ability() -> None:
    pair = tuple(cards("KS", "KH"))
    assert matador_triggered(
        boss_state("the_ox", ox_hand=HandType.PAIR), STORE, pair, HandType.PAIR
    )
    assert not matador_triggered(
        boss_state("the_ox", ox_hand=HandType.FLUSH), STORE, pair, HandType.PAIR
    )
    # The Arm: only when the hand's level can drop (level 2 or up), per the wiki's Matador page.
    assert not matador_triggered(boss_state("the_arm"), STORE, pair, HandType.PAIR)
    assert matador_triggered(
        boss_state("the_psychic"), STORE, tuple(cards("KS", "KH")), HandType.PAIR
    )
    assert not matador_triggered(
        boss_state("the_psychic"),
        STORE,
        tuple(cards("KS", "KH", "2C", "3D", "4S")),
        HandType.STRAIGHT,
    )


def test_matador_trigger_for_debuffing_bosses_needs_a_debuffed_card() -> None:
    clean = tuple(cards("KS", "KH"))
    debuffed = (replace(card("KS"), debuffed=True), card("KH"))
    assert not matador_triggered(boss_state("the_club"), STORE, clean, HandType.PAIR)
    assert matador_triggered(boss_state("the_club"), STORE, debuffed, HandType.PAIR)


def test_matador_never_triggers_for_a_blind_it_is_not_compatible_with() -> None:
    assert not matador_triggered(
        boss_state("the_tooth"), STORE, tuple(cards("KS")), HandType.HIGH_CARD
    )
    assert not matador_triggered(boss_state(None), STORE, tuple(cards("KS")), HandType.HIGH_CARD)


# --- family 6: retriggers -------------------------------------------------------------------


def test_mime_repeats_held_cards_once() -> None:
    with_mime = score(["KS", "KH"], ("mime",), held=["9C"])
    without = score(["KS", "KH"], (), held=["9C"])
    assert repeats(with_mime, "held") == 1
    assert repeats(without, "held") == 0


def test_dusk_retriggers_every_played_card_only_on_the_final_hand() -> None:
    assert repeats(score(["KS", "KH"], ("dusk",), final=True), "card") == 2
    assert repeats(score(["KS", "KH"], ("dusk",), final=False), "card") == 0


def test_hack_retriggers_only_2_to_5() -> None:
    assert repeats(score(["2S", "2H"], ("hack",)), "card") == 2
    assert repeats(score(["KS", "KH"], ("hack",)), "card") == 0


def test_sock_and_buskin_retriggers_face_cards_only() -> None:
    assert repeats(score(["KS", "KH"], ("sock_and_buskin",)), "card") == 2
    assert repeats(score(["2S", "2H"], ("sock_and_buskin",)), "card") == 0


def test_hanging_chad_retriggers_the_first_scoring_card_twice() -> None:
    b = score(["KS", "KH"], ("hanging_chad",))
    assert repeats(b, "card:0") == 2
    assert repeats(b, "card:1") == 0


def test_retriggers_from_several_sources_add() -> None:
    b = score(["KS", "KH"], ("hanging_chad", "hanging_chad"))
    assert repeats(b, "card:0") == 4


def test_retrigger_repeats_the_per_card_joker_effects() -> None:
    # Golden Ticket pays on every scoring of a Gold card, so a retrigger pays again.
    gold = card("5S", enhancement="gold")
    # Hanging Chad repeats the first scoring card (the Gold card) twice: 3 payouts in all.
    b = score([gold, card("5H")], ("hanging_chad", "golden_ticket"))
    assert b.money == 4 * 3


def test_seltzer_retriggers_the_first_ten_hands_then_leaves_after_the_tenth() -> None:
    assert Seltzer().retriggers(ctx(), card("KS"), [], []) == 1
    tenth = JokerInstance(id="seltzer", counter=9)
    assert repeats(score(["KS", "KH"], (tenth,)), "card") == 2
    # Destroyed on the hand that makes the counter 10, through on_hand_resolved (not round end).
    assert Seltzer(tenth).on_hand_resolved(ctx(), []) is None
    assert Seltzer(JokerInstance(id="seltzer", counter=10)).on_hand_resolved(ctx(), []) == Effect(
        destroy_self=True
    )
    spent = JokerInstance(id="seltzer", counter=10)
    assert repeats(score(["KS", "KH"], (spent,)), "card") == 0


def test_seltzer_counts_each_played_hand() -> None:
    b = score(["KS", "KH"], ("seltzer",))
    assert b.joker_updates == ((0, 1, 0, False),)


def test_acrobat_is_x3_on_the_final_hand_only() -> None:
    base = score(["KS", "KH"], ("acrobat",), final=False)
    final = score(["KS", "KH"], ("acrobat",), final=True)
    assert final.mult == base.mult * 3


# --- integration through the engine ---------------------------------------------------------


def test_faceless_pays_when_the_engine_discards_three_faces() -> None:
    state = run_with("faceless_joker", hand=["KS", "QH", "JD", "2C", "3D"])
    after = step(state, STORE, Discard((0, 1, 2))).state
    assert after.money == state.money + 5


def test_trading_card_destroys_the_discarded_card_from_the_run_deck() -> None:
    state = run_with("trading_card", hand=["KS", "2C", "3D", "4H", "5S"])
    assert card("KS") in state.deck_cards
    after = step(state, STORE, Discard((0,))).state
    assert after.money == state.money + 3
    assert card("KS") not in after.deck_cards
    assert len(after.deck_cards) == len(state.deck_cards) - 1


def test_burnt_joker_levels_up_the_hand_on_the_first_discard() -> None:
    state = run_with("burnt_joker", hand=["2S", "2H", "5C", "7D", "9S"])
    before = state.hand_levels[HandType.PAIR].level
    after = step(state, STORE, Discard((0, 1))).state
    assert after.hand_levels[HandType.PAIR].level == before + 1


def test_mail_in_rebate_pays_for_the_round_rank_discarded() -> None:
    state = run_with("mail_in_rebate", hand=["KS", "KH", "2C", "3D", "4S"])
    state = replace(state, round=replace(state.round, round_rank=Rank.KING))
    after = step(state, STORE, Discard((0, 1))).state
    assert after.money == state.money + 10


def test_round_rank_is_drawn_only_when_mail_in_rebate_is_owned() -> None:
    plain = started_run(1, STORE)
    assert plain.round is not None
    assert plain.round.round_rank is None
    assert plain.round.round_hand is None
    state = replace(
        new_run(1, STORE), jokers=(make_joker("mail_in_rebate"), make_joker("to_do_list"))
    )
    dealt = step(state, STORE, SelectBlind()).state
    assert dealt.round is not None
    assert dealt.round.round_rank is not None
    assert dealt.round.round_hand is not None


def test_to_do_list_pays_on_a_played_hand_of_the_round_hand() -> None:
    state = run_with("to_do_list", hand=["KS", "KH", "2C", "3D", "9S"])
    state = replace(
        state,
        round=replace(
            state.round,
            hand=state.round.hand,
            blind=replace(state.round.blind, target_chips=10**9),
        ),
    )
    state = replace(state, round=replace(state.round, round_hand=HandType.PAIR))
    after = step(state, STORE, PlayCards((0, 1))).state
    assert after.money == state.money + 4


def test_every_joker_in_this_family_is_registered_under_its_yaml_id() -> None:
    from balatro.jokers import JOKER_CLASSES

    for name in (
        "faceless_joker",
        "trading_card",
        "burnt_joker",
        "mail_in_rebate",
        "to_do_list",
        "egg",
        "gift_card",
        "golden_joker",
        "rocket",
        "delayed_gratification",
        "cloud_9",
        "to_the_moon",
        "matador",
        "golden_ticket",
        "rough_gem",
        "mime",
        "dusk",
        "seltzer",
        "sock_and_buskin",
        "hanging_chad",
        "hack",
        "acrobat",
    ):
        assert name in JOKER_CLASSES, name
        assert issubclass(JOKER_CLASSES[name], JokerBase)


def test_matador_ignores_a_debuffed_card_that_does_not_score() -> None:
    """Wiki, Matador: a debuffed kicker in a High Card does not trigger it."""
    played = (card("KS"), replace(card("2C"), debuffed=True))
    state = boss_state("the_club")
    assert not matador_triggered(state, STORE, played, HandType.HIGH_CARD, (0,))
    assert matador_triggered(state, STORE, played, HandType.HIGH_CARD, (1,))
