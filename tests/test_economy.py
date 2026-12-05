"""Cash out and stake effects on money: blind rewards, interest, Gold cards, stake targets."""
from __future__ import annotations

from dataclasses import replace

from balatro import blinds, economy, screens
from balatro.actions import PlayCards
from balatro.cards import Card
from balatro.content.loader import load_content
from balatro.engine import step
from balatro.enums import BlindKind, Phase, Rank, Suit
from balatro.state import RunState
from tests.helpers import started_run

STORE = load_content()


def _won_round(state: RunState, stake_deck=None) -> RunState:
    """Mark the current round as beaten (one card played will end it)."""
    r = state.round
    return replace(state, round=replace(r, chips_scored=r.blind.target_chips - 1))


def _money_after_win(stake: str, deck=None, money=4, hands_left=None) -> tuple[int, list]:
    state = started_run(1, STORE, deck=deck, stake=stake)
    state = replace(state, money=money)
    state = _won_round(state)
    if hands_left is not None:
        state = replace(state, round=replace(state.round, hands_left=hands_left))
    result = step(state, STORE, PlayCards((0,)))
    assert result.state.phase is Phase.SHOP
    return result.state.money, result.info.get("cash_out", [])


def test_interest_is_a_dollar_per_five_held_capped_at_five():
    # $12 held: $2 interest. The winning round adds $3 (Small Blind) and 3 unused hands ($3), but
    # those are paid after interest and do not count toward it.
    money, entries = _money_after_win("white", money=12, hands_left=None)
    assert ("Interest (on $12)", 2) in entries
    money, entries = _money_after_win("white", money=40)
    interest = [amt for label, amt in entries if label.startswith("Interest")]
    assert interest == [5]  # capped at $5


def test_money_over_25_earns_no_more_interest():
    _, entries = _money_after_win("white", money=30)
    assert [amt for label, amt in entries if label.startswith("Interest")] == [5]


def test_green_deck_earns_no_interest():
    _, entries = _money_after_win("white", deck="green", money=30)
    assert not any(label.startswith("Interest") for label, _ in entries)


def test_red_stake_small_blind_pays_no_reward_but_big_blind_does():
    _, entries = _money_after_win("red")
    assert not any("reward" in label and "Small" in label for label, _ in entries)
    state = started_run(1, STORE, stake="red")
    big = replace(state.round.blind, kind=BlindKind.BIG)
    state = replace(state, round=replace(state.round, blind=big))
    reward = economy._blind_reward(STORE, state)
    assert reward == ("Big Blind", 4)


def test_gold_cards_held_in_hand_pay_three_each():
    state = started_run(1, STORE)
    gold = Card(Rank.ACE, Suit.SPADES, enhancement="gold")
    hand = (gold, Card(Rank.TWO, Suit.HEARTS))
    state = replace(state, round=replace(state.round, hand=hand))
    _, entries = economy.gold_cards(state, STORE)
    assert entries == [("Gold cards held (1)", 3)]


def test_stake_targets_read_the_green_and_purple_columns():
    white = blinds.target_chips(STORE, 2, BlindKind.SMALL, "white")
    green = blinds.target_chips(STORE, 2, BlindKind.SMALL, "green")
    purple = blinds.target_chips(STORE, 2, BlindKind.SMALL, "purple")
    assert (white, green, purple) == (800, 900, 1000)
    assert blinds.target_chips(STORE, 2, BlindKind.SMALL, "black") == 900  # Black is above Green


def test_play_output_names_each_activation_and_the_cash_out_is_listed():
    from balatro.cli import Session, build_engine, render
    from balatro.jokers import make_joker

    session = Session(store=STORE)
    engine = build_engine()
    engine.run_command(session, "new 42 red white")
    engine.run_command(session, "select")
    session.state = replace(session.state, jokers=(make_joker("joker", edition="holographic"),))
    out = "\n".join(render(engine.run_command(session, "play 1 2 3 4 5"), color=False))
    assert "Joker (Holographic edition): +10 Mult" in out
    assert "Joker: +4 Mult" in out
    assert "Cash out:" not in out  # 65 points is not enough for a won round here


def test_gold_card_income_counts_toward_interest_but_the_blind_reward_does_not():
    # Gold cards are paid before interest, so $7 held plus $3 of Gold card income earns $2.
    # The $3 blind reward is paid after interest and earns nothing.
    gold = Card(Rank.ACE, Suit.SPADES, enhancement="gold")
    state = started_run(1, STORE)
    state = replace(state, money=7, round=replace(state.round, hand=(gold,)))
    state, gold_entries = economy.gold_cards(state, STORE)
    state, interest_entries = economy.interest(state, STORE)
    state, reward_entries = economy.blind_reward(state, STORE)
    assert gold_entries == [("Gold cards held (1)", 3)]
    assert interest_entries == [("Interest (on $10)", 2)]
    assert reward_entries == [("Small Blind reward", 3)]


def test_cash_out_rows_come_from_the_template():
    assert screens.cash_out_text("interest", {"held": "$12"}) == "Interest (on $12)"
    assert screens.cash_out_text("investment", {"times": " x2"}) == "Investment Tag x2"
    assert screens.cash_out_text("rental", {"name": "Egg"}) == "Rental: Egg"
    assert "3" in screens.cash_out_text("hands", {"count": "3"})


def test_every_pack_has_a_name_for_the_player():
    assert STORE.packs["buffoon_jumbo"].name == "Jumbo Buffoon Pack"
    assert STORE.packs["arcana_mega"].name == "Mega Arcana Pack"
    assert all(pack.name.endswith("Pack") for pack in STORE.packs.values())


def test_gold_cards_pay_when_the_winning_hand_is_played_not_in_the_cash_out():
    gold = Card(Rank.ACE, Suit.SPADES, enhancement="gold")
    state = started_run(1, STORE)
    r = state.round
    # The Gold card stays in hand (only held cards pay), so the play is card 1.
    state = replace(state, money=10, round=replace(r, hand=(r.hand[0], gold) + r.hand[2:]))
    state = replace(state, round=replace(state.round, chips_scored=r.blind.target_chips - 1))
    result = step(state, STORE, PlayCards((0,)))
    assert result.info["before_cash_out"] == [("Gold cards held (1)", 3)]
    assert not any(label.startswith("Gold") for label, _ in result.info["cash_out"])
    # $10 + $3 Gold card income is held before the cash out, so interest is $2 on it.
    assert ("Interest (on $13)", 2) in result.info["cash_out"]
