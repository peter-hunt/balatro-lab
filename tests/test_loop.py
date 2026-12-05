"""The main loop: phase transitions, the pack overlay, shop legality and reordering."""
from __future__ import annotations

from dataclasses import replace

import pytest

from balatro.actions import (
    BuyOffer,
    LeaveShop,
    MoveJoker,
    OpenPack,
    PickPackItem,
    PlayCards,
    SelectBlind,
    SkipPack,
    UseConsumable,
)
from balatro.blinds import BlindInfo
from balatro.content.loader import load_content
from balatro.content.registry import Registry
from balatro.content.schema import BlindDef
from balatro.engine import legal_actions, step
from balatro.enums import BlindKind, Phase
from balatro.jokers import JokerBase
from balatro.state import Offer, PackChoice, PackState, ShopState
from tests.helpers import started_run

STORE = load_content()


def _store_with_test_boss():
    """A store whose only boss is a placeholder, so the loop test does not depend on boss draws.

    The real bosses are removed from this copy only.
    """
    store = load_content()
    bosses_removed = {k: store.blinds[k] for k in store.blinds if store.blinds[k].kind != "boss"}
    bosses_removed["test_boss"] = BlindDef(
        id="test_boss",
        name="Test Boss",
        kind="boss",
        chips_multiplier=2.0,
        description="Placeholder for the loop test.",
        min_ante=None,
        reward=5,
        matador_compatible=False,
        showdown=False,
    )
    return replace(store, blinds=Registry.from_mapping("blind", bosses_removed))


class _Dummy(JokerBase):
    id = "dummy"  # not in content: only used for identity and slot order in these tests


def _win(state):
    """Make the current round trivially winnable, then play one hand to win it."""
    r = state.round
    easy = replace(r, blind=BlindInfo(r.blind.kind, r.blind.ante, target_chips=1))
    result = step(replace(state, round=easy), STORE, PlayCards((0,)))
    return result.state


def _shop(state, money=4, offers=(), jokers=()):
    return replace(
        state,
        phase=Phase.SHOP,
        round=None,
        money=money,
        jokers=jokers,
        shop=ShopState(offers=offers, reroll_cost=5, random_slots=0),
    )


def test_full_loop_small_big_boss_then_next_ante():
    store = _store_with_test_boss()
    state = started_run(3, store)
    assert state.round.blind.kind is BlindKind.SMALL

    state = _win(state)
    assert state.phase is Phase.SHOP and state.next_blind is BlindKind.BIG
    assert state.ante == 1

    state = step(state, store, LeaveShop()).state
    assert state.phase is Phase.BLIND_SELECT
    assert legal_actions(state) == (SelectBlind(skip=False), SelectBlind(skip=True))

    state = step(state, store, SelectBlind()).state
    assert state.phase is Phase.PLAYING and state.round.blind.kind is BlindKind.BIG

    state = _win(state)
    state = step(state, store, LeaveShop()).state
    state = step(state, store, SelectBlind()).state
    assert state.round.blind.kind is BlindKind.BOSS

    state = _win(state)
    assert state.phase is Phase.SHOP
    assert state.ante == 2 and state.next_blind is BlindKind.SMALL


def test_boss_in_final_ante_wins_the_run():
    state = started_run(3, STORE)
    state = replace(state, ante=STORE.rules.max_ante)
    state = replace(state, round=replace(state.round, blind=BlindInfo(BlindKind.BOSS, 8, 1)))
    result = step(state, STORE, PlayCards((0,)))
    assert result.done
    assert result.state.phase is Phase.WON
    assert legal_actions(result.state) == ()


def test_blind_select_offers_play_and_skip_but_never_skip_the_boss():
    state = replace(started_run(3, STORE), phase=Phase.BLIND_SELECT, round=None)
    assert legal_actions(state) == (SelectBlind(skip=False), SelectBlind(skip=True))
    boss = replace(state, next_blind=BlindKind.BOSS)
    assert SelectBlind(skip=True) not in legal_actions(boss)


def test_shop_legal_actions_follow_money_and_offer_kind():
    base = started_run(3, STORE)
    offers = (Offer("joker", "joker", 5), Offer("pack", "arcana_pack", 4))

    poor = legal_actions(_shop(base, money=4, offers=offers))
    assert LeaveShop() in poor
    assert OpenPack(1) in poor  # pack costs 4, affordable
    assert BuyOffer(0) not in poor  # joker costs 5

    rich = legal_actions(_shop(base, money=10, offers=offers))
    assert BuyOffer(0) in rich and OpenPack(1) in rich
    assert not any(isinstance(a, OpenPack) and a.slot == 0 for a in rich)


def test_pack_overlay_hides_everything_but_pack_actions():
    base = started_run(3, STORE)
    pack = PackState(
        pack_id="arcana",
        choices=(
            PackChoice("planet", "pluto", "none", 0),
            PackChoice("tarot", "the_magician", "hand", 2),  # needs targets: not offered yet
        ),
        picks_remaining=1,
        return_phase=Phase.SHOP,
    )
    state = replace(_shop(base, money=10), pack=pack)
    assert legal_actions(state) == (PickPackItem(0), SkipPack())


def test_terminal_phases_have_no_actions():
    base = started_run(3, STORE)
    assert legal_actions(replace(base, phase=Phase.WON)) == ()
    assert legal_actions(replace(base, phase=Phase.LOST)) == ()


def test_reordering_is_legal_in_every_non_terminal_phase():
    base = started_run(3, STORE)
    jokers = (_Dummy(), _Dummy(), _Dummy())
    for state in (
        replace(base, jokers=jokers),
        replace(base, phase=Phase.BLIND_SELECT, round=None, jokers=jokers),
        _shop(base, jokers=jokers),
    ):
        assert MoveJoker(0, 2) in legal_actions(state)


def test_move_joker_removes_then_inserts():
    base = started_run(3, STORE)
    a, b, c = _Dummy(), _Dummy(), _Dummy()
    state = replace(base, jokers=(a, b, c))
    moved = step(state, STORE, MoveJoker(0, 2)).state
    assert moved.jokers == (b, c, a)
    moved = step(state, STORE, MoveJoker(2, 0)).state
    assert moved.jokers == (c, a, b)


def test_unimplemented_actions_are_not_offered():
    state = started_run(3, STORE)
    assert not any(isinstance(a, UseConsumable) for a in legal_actions(state))
    with pytest.raises(ValueError):
        step(state, STORE, UseConsumable(0))


def test_entering_the_shop_fills_every_slot_and_always_allows_leave():
    state = _win(started_run(3, STORE))
    assert state.shop is not None
    assert len(state.shop.offers) == 5  # 2 random, 2 packs, 1 voucher
    assert all(offer is not None for offer in state.shop.offers)
    assert LeaveShop() in legal_actions(state)
