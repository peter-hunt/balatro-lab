"""Hand order: sorting (a CLI setting), refilling played slots, play order, cash-out order, pack
hands and To Do List. The engine never sorts; the CLI sorts only when its session says so."""
from __future__ import annotations

from dataclasses import replace

from balatro import screens
from balatro.actions import Discard, PlayCards
from balatro.cards import Card
from balatro.cli import Session, build_engine, render
from balatro.cli.render import with_sidebar
from balatro.content.loader import load_content
from balatro.engine import legal_actions, step
from balatro.enums import HandType, Rank, Suit
from balatro.jokers import make_joker
from tests.helpers import started_run

STORE = load_content()


def _out(session: Session, text: str, engine=None) -> str:
    result = with_sidebar((engine or build_engine()).run_command(session, text), session.state)
    return "\n".join(render(result))


def test_the_default_sort_is_by_rank_high_to_low_and_off_keeps_the_deal_order():
    ranked = Session(store=STORE)
    _out(ranked, "new 42")
    _out(ranked, "select")
    values = [c.rank.value for c in ranked.state.round.hand]
    assert values == sorted(values, reverse=True)
    raw = Session(store=STORE, sort_mode="off")
    _out(raw, "new 42")
    _out(raw, "select")
    assert [c.rank.value for c in raw.state.round.hand] != values  # the deal is not sorted


def test_the_sort_command_sorts_now_and_rejects_unknown_modes():
    session = Session(store=STORE, sort_mode="off")
    engine = build_engine()
    _out(session, "new 42", engine)
    _out(session, "select", engine)
    assert "Sorting by suit" in _out(session, "sort suit", engine)
    suits = [c.suit for c in session.state.round.hand]
    order = [Suit.SPADES, Suit.HEARTS, Suit.CLUBS, Suit.DIAMONDS]
    assert suits == sorted(suits, key=order.index)
    assert "Sort what?" in _out(session, "sort nonsense", engine)
    assert "Sort: suit" in _out(session, "sort", engine)


def test_the_hand_is_one_row_of_cards_with_the_positions_in_a_row_under_it():
    session = Session(store=STORE)
    _out(session, "new 42")
    lines = _out(session, "select").splitlines()
    i = lines.index("Hand")
    assert lines[i + 2].split() == [str(n) for n in range(1, 9)]
    assert len(lines[i + 1].split()) == 8
    assert all(not part.isdigit() or len(part) > 1 for part in lines[i + 1].split())  # no indices


def test_new_cards_fill_the_slots_of_the_played_cards_when_unsorted():
    state = started_run(42, STORE)
    hand = state.round.hand
    after = step(state, STORE, PlayCards((1, 3))).state.round.hand
    assert [after[i] for i in (0, 2, 4, 5, 6, 7)] == [hand[i] for i in (0, 2, 4, 5, 6, 7)]
    assert after[1] not in hand and after[3] not in hand  # drawn into slots 2 and 4
    gone = step(state, STORE, Discard((0,))).state.round.hand
    assert gone[1:] == hand[1:] and gone[0] not in hand


def test_play_triggers_cards_in_the_order_typed():
    session = Session(store=STORE, sort_mode="off")
    engine = build_engine()
    _out(session, "new 42", engine)
    _out(session, "select", engine)
    rest = session.state.round.hand[2:]
    hand = (Card(Rank.KING, Suit.HEARTS), Card(Rank.KING, Suit.SPADES), *rest)
    session.state = replace(session.state, round=replace(session.state.round, hand=hand))
    assert PlayCards((1, 0)) not in legal_actions(session.state, STORE)  # legal lists sorted plays
    out = _out(session, "play 2 1", engine)
    assert session.history[-1] == PlayCards((1, 0))  # the typed order is kept
    assert "Played K♠ K♥." in out
    assert out.index("K♠: +10 Chips") < out.index("K♥: +10 Chips")  # the first typed scores first
    # The same two cards typed the other way round score in the other order, to the same total.
    session.state = replace(
        session.state, round=replace(session.state.round, hand=hand, chips_scored=0)
    )
    again = _out(session, "play 1 2", engine)
    assert again.index("K♥: +10 Chips") < again.index("K♠: +10 Chips")


def test_the_play_command_shows_the_hand_after_drawing_back_up():
    session = Session(store=STORE, sort_mode="off")
    engine = build_engine()
    _out(session, "new 42", engine)
    _out(session, "select", engine)
    out = _out(session, "play 4 2", engine)
    lines = out.splitlines()
    assert lines.index("Hand") > next(i for i, line in enumerate(lines) if line.startswith("="))
    assert len(session.state.round.hand) == 8


def test_cash_out_rows_follow_the_template_order():
    labels = [
        "Golden Joker",
        "Interest (on $12)",
        "2 Remaining Hands ($1 each)",
        "Small Blind Reward",
        "Investment Tag x2",
        "Unused Discards (2)",
    ]
    ordered = [labels[i] for i in screens.cash_out_order(labels)]
    assert ordered == [
        "Small Blind Reward",
        "2 Remaining Hands ($1 each)",
        "Unused Discards (2)",
        "Interest (on $12)",
        "Investment Tag x2",
        "Golden Joker",
    ]


def test_rental_is_paid_before_the_cash_out_and_is_not_one_of_its_rows():
    state = started_run(1, STORE)
    egg = make_joker("egg", stickers=("rental",))
    state = replace(
        state,
        jokers=(egg,),
        money=10,
        round=replace(state.round, chips_scored=state.round.blind.target_chips - 1),
    )
    play = next(a for a in legal_actions(state, STORE) if isinstance(a, PlayCards))
    result = step(state, STORE, play)
    assert any(label.startswith("Rental") for label, _ in result.info["before_cash_out"])
    assert not any(label.startswith("Rental") for label, _ in result.info["cash_out"])
    interest = next(amount for label, amount in result.info["cash_out"] if "Interest" in label)
    assert interest == (10 - 3) // 5  # figured on the money left after Rental


def test_to_do_list_pays_on_its_hand_and_the_row_shows_what_it_is_set_to():
    session = Session(store=STORE, sort_mode="off")
    engine = build_engine()
    _out(session, "new 42", engine)
    session.state = replace(session.state, jokers=(make_joker("to_do_list"),))
    entering = _out(session, "select", engine)
    target = session.state.round.round_hand
    assert target is not None
    name = target.value.replace("_", " ").title()
    assert f"To Do List is set to {name} this round." in entering
    assert f"→ {name}" in _out(session, "state", engine)
    assert f"poker hand is a {name}" in _out(session, "joker", engine)
    # A hand that is that type pays $4.
    rnd = replace(session.state.round, round_hand=HandType.HIGH_CARD)
    state = replace(session.state, round=rnd)
    result = step(state, STORE, PlayCards((0,)))
    assert result.state.money == state.money + 4


def _won_round(state, jokers):
    """The state one point short of the target, with these jokers, and a play that wins."""
    from balatro.run_setup import refresh_round_choices

    state = refresh_round_choices(
        replace(state, jokers=jokers), STORE, ante=1, blind=0, redraw=False
    )
    state = replace(
        state,
        round=replace(
            state.round,
            chips_scored=state.round.blind.target_chips - 1,
            round_hand=state.todo_hand,
        ),
    )
    play = next(a for a in legal_actions(state, STORE) if isinstance(a, PlayCards))
    return state, play


def test_round_picks_change_at_the_end_of_the_round_so_the_shop_shows_the_new_one():
    base = started_run(5, STORE)
    jokers = (make_joker("to_do_list"), make_joker("mail_in_rebate"), make_joker("castle"))
    state, play = _won_round(base, jokers)
    before = (state.todo_hand, state.mail_rank, state.castle_suit)
    assert None not in before  # picked when the blind started
    assert state.round.round_hand is state.todo_hand
    shop = step(state, STORE, play).state
    assert shop.round is None and shop.shop is not None
    assert shop.todo_hand is not state.todo_hand  # a different hand
    assert shop.todo_hand is not None and shop.mail_rank is not None
    assert shop.castle_suit is not None
    # The next blind starts with the pick the shop showed.
    leave = next(a for a in legal_actions(shop, STORE) if a.__class__.__name__ == "LeaveShop")
    nxt = step(shop, STORE, leave).state
    entered = step(nxt, STORE, next(a for a in legal_actions(nxt, STORE))).state
    assert entered.round.round_hand is shop.todo_hand


def test_ancient_joker_and_the_idol_also_change_at_the_end_of_the_round():
    base = started_run(5, STORE)
    state, play = _won_round(base, (make_joker("ancient_joker"), make_joker("the_idol")))
    # They pick when first owned, at the blind's start, then again when the round ends.
    assert all(j.counter == 0 for j in state.jokers)
    shop = step(state, STORE, play).state
    assert all(j.counter > 0 for j in shop.jokers)  # chosen by the end of the round


def test_a_to_do_list_bought_in_the_shop_is_set_at_once():
    state, play = _won_round(started_run(5, STORE), ())
    shop = step(state, STORE, play).state
    bought = step_with_joker(shop)
    assert bought.todo_hand is not None


def step_with_joker(shop):
    """The shop state after a To Do List joins the run (any action settles the pick)."""
    from balatro.actions import LeaveShop

    owned = replace(shop, jokers=(make_joker("to_do_list"),))
    assert owned.todo_hand is None
    return step(owned, STORE, LeaveShop()).state
