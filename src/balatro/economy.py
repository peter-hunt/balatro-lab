"""Cash out: the money paid when a blind is beaten, in the order the game shows it.

Each stage takes the state and returns (state, entries), where an entry is (label, amount) and
the state already has the amount added. The engine runs the stages in order (ROUND_END_STAGES in
engine.py). The labels are the rows of templates/cash_out.txt, except Gold cards.

Before the cash out, when the winning hand is played (engine._settle): Rental is charged
(stickers.round_end), then Gold cards held in hand pay $3 each (gold_cards). Both are printed above
"Cash out:", and both change the money that interest is paid on.

The cash out, in order:
  1. Interest: $1 for every $5 held, capped at $5 ($10 with Seed Money, $20 with Money Tree).
     Money over $25 earns nothing.
     Negative money earns nothing. Green Deck earns no interest (rules.earns_interest).
     Interest is paid before the other payouts, so the money it is paid on is the money held
     before the cash out, including the Gold card income. Blind reward, hands, discards, tags and
     jokers do not count.
  2. Blind reward: Small $3, Big $4, Boss $5, Showdown $8 (blinds.yaml). Red Stake: Small pays 0.
  3. Investment Tag, then unused hands and discards: rules.hand_end_money and discard_end_money
     (base $1 per hand; Green Deck $2 per hand and $1 per discard).
  4. Jokers' round-end money (jokers.py), last.
"""
from __future__ import annotations

from dataclasses import replace

from balatro import screens, unlocks, vouchers
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind
from balatro.jokers import is_debuffed
from balatro.state import RunState

Entry = tuple[str, int]

INTEREST_STEP = 5  # $ held per $1 of interest
INTEREST_CAP = 5  # $ per round, base cap; vouchers.interest_cap gives the owned cap
GOLD_CARD_PAY = 3
RED_STAKE_LEVEL = 2  # Red Stake: Small Blind pays no reward money


def _pay(state: RunState, label: str, amount: int) -> tuple[RunState, list[Entry]]:
    if amount == 0:
        return state, []
    return replace(state, money=state.money + amount), [(label, amount)]


def _blind_reward(store: ContentStore, state: RunState) -> tuple[str, int]:
    """Name and reward of the blind just beaten. A boss round pays its own boss's reward; the
    fallback (no boss named) is only for hand-made test states."""
    if state.round is None:
        raise ValueError("no blind in progress; there is no reward to pay")
    blind = state.round.blind
    if blind.kind is BlindKind.BOSS:
        if blind.boss_id is not None:
            d = store.blinds[blind.boss_id]
            return d.name, d.reward
        rewards = {b.reward for b in store.blinds.values() if b.kind == "boss" and not b.showdown}
        if len(rewards) != 1:
            raise ValueError(f"boss rewards differ ({sorted(rewards)}); choose the boss first")
        return "Boss Blind", rewards.pop()
    matches = [b for b in store.blinds.values() if b.kind == blind.kind.value]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {blind.kind.value} blind, found {len(matches)}")
    return matches[0].name, matches[0].reward


def blind_reward(state: RunState, store: ContentStore) -> tuple[RunState, list[Entry]]:
    if state.round is None:
        return state, []
    name, amount = _blind_reward(store, state)
    if state.round.blind.kind is BlindKind.SMALL and _stake_level(state, store) >= RED_STAKE_LEVEL:
        amount = 0
    return _pay(state, screens.cash_out_text("blind_reward", {"name": name}), amount)


def unused_hands(state: RunState, store: ContentStore) -> tuple[RunState, list[Entry]]:
    r = state.round
    if r is None:
        return state, []
    rules = state.rules
    state, entries = _pay(
        state,
        screens.cash_out_text("hands", {"count": str(r.hands_left)}),
        r.hands_left * rules.hand_end_money,
    )
    state, more = _pay(
        state,
        screens.cash_out_text("discards", {"count": str(r.discards_left)}),
        r.discards_left * rules.discard_end_money,
    )
    # Garbage Tag counts every discard left unused at a round's end, whatever it pays.
    state = replace(state, unused_discards=state.unused_discards + r.discards_left)
    return state, entries + more


def gold_cards(state: RunState, store: ContentStore) -> tuple[RunState, list[Entry]]:
    if state.round is None:
        return state, []
    held = sum(1 for card in state.round.hand if card.enhancement == "gold")
    return _pay(state, f"Gold cards held ({held})", held * GOLD_CARD_PAY)


def interest(state: RunState, store: ContentStore) -> tuple[RunState, list[Entry]]:
    if not state.rules.earns_interest or state.money <= 0:
        return state, []
    steps = min(vouchers.interest_cap(state), state.money // INTEREST_STEP)
    # To the Moon: each live copy adds one more $1 per $5 (the same capped steps as the base).
    to_the_moon = sum(
        1 for joker in state.jokers if joker.id == "to_the_moon" and not is_debuffed(joker, store)
    )
    amount = steps * (1 + to_the_moon)
    state = unlocks.interest_round(state, steps >= vouchers.interest_cap(state))
    return _pay(state, screens.cash_out_text("interest", {"held": f"${state.money}"}), amount)


def _stake_level(state: RunState, store: ContentStore) -> int:
    return store.stakes[state.stake].level
