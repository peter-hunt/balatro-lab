"""Poker hand detection with joker-modifiable rules.

Evaluation is a pure function of (played cards, EvalRules). The engine builds EvalRules from the
owned jokers before calling evaluate(), so jokers can change which hands exist, not only how
they score.

Modifiers that affect detection:
  Four Fingers: straights and flushes need 4 cards instead of 5
  Shortcut:     straight ranks may skip one rank between neighbours (2-4-5-7-8)
  Smeared:      suit groups share one effective suit for flush detection

Card rules (confirmed):
  Stone cards never form a hand (no rank or suit for detection) but always score.
  Flush is decided from the non-Wild cards actually played, with no search over suits.
  Wild cards join the suit of the non-Wild cards (or form a flush alone).
  Straight Flush is any flush plus any straight in the same played cards; the scoring
  cards are the union of both.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from balatro.cards import Card
from balatro.enums import HandType, Rank, Suit

# Highest first. Verify against the game. Flush ranks above Straight, Full House above Flush.
HAND_HIERARCHY: tuple[HandType, ...] = (
    HandType.FLUSH_FIVE,
    HandType.FLUSH_HOUSE,
    HandType.FIVE_OF_A_KIND,
    HandType.STRAIGHT_FLUSH,
    HandType.FOUR_OF_A_KIND,
    HandType.FULL_HOUSE,
    HandType.FLUSH,
    HandType.STRAIGHT,
    HandType.THREE_OF_A_KIND,
    HandType.TWO_PAIR,
    HandType.PAIR,
    HandType.HIGH_CARD,
)


@dataclass(frozen=True, slots=True)
class EvalRules:
    min_straight_len: int = 5
    min_flush_len: int = 5
    shortcut: bool = False  # rank gaps of 1 allowed
    ace_low: bool = True  # A-2-3-4-5
    ace_high: bool = True  # 10-J-Q-K-A; no wrap-around
    suit_groups: tuple[frozenset[Suit], ...] = ()  # e.g. Smeared: {H, D}, {S, C}

    def effective_suit(self, suit: Suit) -> Suit:
        """Canonical suit for flush checks: the first member of the suit's group."""
        for group in self.suit_groups:
            if suit in group:
                return min(group, key=lambda s: list(Suit).index(s))
        return suit


@dataclass(frozen=True, slots=True)
class HandResult:
    hand_type: HandType
    scoring_indices: tuple[int, ...]  # positions in the played cards that score


def evaluate(played: Sequence[Card], rules: EvalRules = EvalRules()) -> HandResult:
    """Return the highest-ranked hand type the played cards contain, and which cards score.

    "Highest-ranked" means the fixed HAND_HIERARCHY, not the score.
    Cards outside the chosen hand do not score (e.g. the fifth card under Four Fingers).
    """
    if not 1 <= len(played) <= 5:
        raise ValueError(f"a hand is 1 to 5 cards, got {len(played)}")

    # Stone cards take no part in detection, but they always score.
    core = [i for i, card in enumerate(played) if not card.is_stone()]
    stone = tuple(i for i, card in enumerate(played) if card.is_stone())

    candidates = _candidates([played[i] for i in core], rules)
    for hand_type in HAND_HIERARCHY:
        if hand_type in candidates:
            formed = tuple(core[k] for k in candidates[hand_type])
            return HandResult(hand_type, tuple(sorted(set(formed) | set(stone))))
    raise AssertionError("unreachable: high card always matches")


def _candidates(played: Sequence[Card], rules: EvalRules) -> dict[HandType, tuple[int, ...]]:
    """Every hand type the cards contain, mapped to the positions that form it.

    `played` holds only the cards that take part in detection (no Stone cards).
    """
    found: dict[HandType, tuple[int, ...]] = {}
    all_idx = tuple(range(len(played)))

    # Rank groups (pairs, trips, quads, full house, two pair). Five-card forms need 5 cards.
    by_rank: dict[Rank, list[int]] = {}
    for i, card in enumerate(played):
        by_rank.setdefault(card.rank, []).append(i)
    groups = sorted(by_rank.values(), key=len, reverse=True)
    sizes = [len(g) for g in groups]

    flush = find_flush(played, rules)
    straight = find_straight([c.rank.value for c in played], rules)

    if len(played) == 5 and sizes[:1] == [5]:
        found[HandType.FIVE_OF_A_KIND] = all_idx
        if flush is not None and len(flush) == 5:
            found[HandType.FLUSH_FIVE] = all_idx
    if len(played) == 5 and sizes[:2] == [3, 2]:
        found[HandType.FULL_HOUSE] = all_idx
        if flush is not None and len(flush) == 5:
            found[HandType.FLUSH_HOUSE] = all_idx
    if sizes and sizes[0] >= 4:
        found[HandType.FOUR_OF_A_KIND] = tuple(sorted(groups[0]))
    if sizes and sizes[0] >= 3:
        found[HandType.THREE_OF_A_KIND] = tuple(sorted(groups[0]))
    if len(sizes) >= 2 and sizes[0] >= 2 and sizes[1] >= 2:
        found[HandType.TWO_PAIR] = tuple(sorted(groups[0] + groups[1]))
    if sizes and sizes[0] >= 2:
        found[HandType.PAIR] = tuple(sorted(groups[0]))
    # High card is the highest detectable card. With only Stone cards there is no high card
    # to form, so the hand is still High Card and only the Stone cards score.
    found[HandType.HIGH_CARD] = (
        (max(all_idx, key=lambda i: _card_order(played[i])),) if all_idx else ()
    )

    if flush is not None:
        found[HandType.FLUSH] = flush
    if straight is not None:
        found[HandType.STRAIGHT] = straight
    # A flush and a straight in the same played cards make a Straight Flush. The two may use
    # different cards (Four Fingers), and the scoring cards are the union of both.
    if flush is not None and straight is not None:
        found[HandType.STRAIGHT_FLUSH] = tuple(sorted(set(flush) | set(straight)))
    return found


def _card_order(card: Card) -> int:
    return card.rank.value


def find_straight(ranks: Sequence[int], rules: EvalRules) -> tuple[int, ...] | None:
    """Positions of the longest qualifying run of ranks, or None.

    `ranks` are rank values (Ace = 14). A run is consecutive values, or values two apart when
    rules.shortcut is on, and it must be at least rules.min_straight_len long.
    Ace is 14 (high) and/or 1 (low), depending on rules. No wrap-around.
    Every played card whose rank is in the run scores, duplicates included: in 2-2-3-4-5 the
    run is 2-3-4-5 and both 2s score.
    """
    positions: dict[int, list[int]] = {}  # run value -> positions with that value
    for pos, value in enumerate(ranks):
        keys = []
        if value == 14:
            if rules.ace_high:
                keys.append(14)
            if rules.ace_low:
                keys.append(1)
        else:
            keys.append(value)
        for key in keys:
            positions.setdefault(key, []).append(pos)

    values = sorted(positions)
    max_gap = 2 if rules.shortcut else 1
    best: list[int] = []
    run: list[int] = []
    for value in values:
        if run and value - run[-1] <= max_gap:
            run.append(value)
        else:
            run = [value]
        if len(run) > len(best):
            best = list(run)
    if len(best) < rules.min_straight_len:
        return None
    return tuple(sorted(p for v in best for p in positions[v]))


def find_flush(played: Sequence[Card], rules: EvalRules) -> tuple[int, ...] | None:
    """Positions of the cards forming a flush, or None.

    No search over suits. The suits come from the non-Wild cards actually played. A suit
    qualifies when its cards plus the Wild cards reach min_flush_len. The flush is every
    qualifying suit's cards plus all Wild cards. With no non-Wild cards, the Wild cards alone
    are the flush.
    """
    wild = [i for i, card in enumerate(played) if card.enhancement == "wild"]
    by_suit: dict[Suit, list[int]] = {}
    for i, card in enumerate(played):
        if card.enhancement != "wild":
            by_suit.setdefault(rules.effective_suit(card.suit), []).append(i)

    if not by_suit:
        return tuple(wild) if len(wild) >= rules.min_flush_len else None

    members: list[int] = []
    for idxs in by_suit.values():
        if len(idxs) + len(wild) >= rules.min_flush_len:
            members.extend(idxs)
    if not members:
        return None
    return tuple(sorted(set(members) | set(wild)))


def contained_hands(played: Sequence[Card], rules: EvalRules = EvalRules()) -> frozenset[HandType]:
    """Every hand type the played cards contain (a Full House contains a Pair and a Three of a
    Kind; a Straight Flush contains a Straight and a Flush). Stone cards take no part, as in
    `evaluate`. Used by "if played hand contains ..." jokers."""
    core = [card for card in played if not card.is_stone()]
    if not core:
        return frozenset()
    return frozenset(_candidates(core, rules))
