"""A rough score for a play: the hand's level and the chips of its scoring cards, nothing else.

It has no jokers, no enhancement or edition effects and no randomness (Lucky, chance jokers), so
it is the same every time for the same cards and levels. The real score is scoring.score_hand. The
`score` command shows this preview, and the ML policies use it for their estimates (rl/policies).
It does not show the per-step breakdown: that belongs to the play itself, not to a hand on its own.
"""
from __future__ import annotations

from collections.abc import Sequence

from balatro.cards import Card
from balatro.hands import HandResult
from balatro.scoring import HandLevel


def preview_points(played: Sequence[Card], hand: HandResult, level: HandLevel) -> int:
    """Chips times mult for `hand` at `level`: the level's chips plus each scoring card's chips
    (a debuffed card adds none), times the level's mult."""
    chips = level.chips
    for i in hand.scoring_indices:
        if not played[i].debuffed:
            chips += played[i].chips()
    return chips * level.mult
