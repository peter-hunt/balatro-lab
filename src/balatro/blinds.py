"""Blind targets, boss selection and boss rerolls. Numbers come from content (blinds, antes).

Boss selection (balatrowiki.org, Blinds and Antes):
  - The boss of an Ante is chosen when the Ante starts (assign_boss), then kept until it is played.
  - Only bosses whose min_ante is reached are eligible. Ante 1 has 8 of them.
  - Only the eligible bosses with the fewest appearances so far can be chosen. So no boss returns
    until every eligible boss has appeared, whether it was defeated or rerolled.
  - Antes that are multiples of rules.max_ante (8, 16, ...) draw from the Showdown Blinds instead.
  - A reroll counts the boss it replaces as an appearance, and then draws again the same way.

Boss rules live in bosses.py. This module only picks the boss and sets its target.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from balatro import bosses
from balatro.content.registry import ContentStore
from balatro.content.schema import BlindDef
from balatro.enums import BlindKind, Phase
from balatro.rng import RngState, stream_key

if TYPE_CHECKING:
    from balatro.state import RunState

GREEN_STAKE_LEVEL = 3  # stakes.yaml: scales the required score per ante
PURPLE_STAKE_LEVEL = 6
REROLL_COST = 10  # Director's Cut and Retcon: $10 per roll (vouchers.yaml)
DIRECTORS_CUT_ROLLS_PER_ANTE = 1


@dataclass(frozen=True, slots=True)
class BlindInfo:
    kind: BlindKind
    ante: int
    target_chips: int
    boss_id: str | None = None  # id in blinds.yaml, only for BOSS


def target_chips(
    store: ContentStore,
    ante: int,
    kind: BlindKind,
    stake: str = "white",
    boss_id: str | None = None,
) -> int:
    """Ante base chips times the blind's multiplier (blinds.yaml), rounded down.

    For a boss, pass its id: The Wall is 4x, Violet Vessel 6x, The Needle 1x, the rest 2x.
    Without an id, the kind must match exactly one blind (only the small and big blinds do).

    The base comes from antes.yaml, in the column for the stake: White, Green (Green Stake and
    up to Purple) or Purple (Purple Stake and up). Stakes scale the requirement; they do not add.
    """
    ante = max(ante, 0)  # antes.yaml's row 0 stands for "0 and lower" (Hieroglyph, Petroglyph)
    if ante not in store.antes:
        raise ValueError(f"ante {ante} is outside the content table")
    if boss_id is not None:
        blind = store.blinds[boss_id]
        if blind.kind != kind.value:
            raise ValueError(f"{boss_id} is a {blind.kind} blind, not {kind.value}")
    else:
        matches = [b for b in store.blinds.values() if b.kind == kind.value]
        if len(matches) != 1:
            raise ValueError(f"expected exactly one {kind.value} blind, found {len(matches)}")
        blind = matches[0]
    level = store.stakes[stake].level
    row = store.antes[ante]
    if level >= PURPLE_STAKE_LEVEL:
        base = row.purple
    elif level >= GREEN_STAKE_LEVEL:
        base = row.green
    else:
        base = row.white
    return int(base * blind.chips_multiplier)


def boss_pool(store: ContentStore, ante: int) -> tuple[BlindDef, ...]:
    """Bosses that may be drawn this ante, sorted by id. Multiples of max_ante draw Showdown."""
    showdown_ante = ante >= store.rules.max_ante and ante % store.rules.max_ante == 0
    pool = [
        b
        for b in store.blinds.values()
        if b.kind == BlindKind.BOSS.value
        and b.showdown == showdown_ante
        and (showdown_ante or b.min_ante is None or b.min_ante <= max(ante, 1))
    ]
    return tuple(sorted(pool, key=lambda b: b.id))


def choose_boss(
    store: ContentStore, ante: int, rng: RngState, counts: Mapping[str, int]
) -> tuple[str, RngState]:
    """Draw a boss id: uniform among the pool's bosses with the fewest appearances (`counts`)."""
    pool = boss_pool(store, ante)
    if not pool:
        raise ValueError(f"no boss is eligible in ante {ante}")
    fewest = min(counts.get(b.id, 0) for b in pool)
    candidates = [b.id for b in pool if counts.get(b.id, 0) == fewest]
    index, rng = rng.draw_index(stream_key("boss", ante=ante), len(candidates))
    return candidates[index], rng


def assign_boss(state: RunState, store: ContentStore) -> RunState:
    """Choose the boss for the state's current ante. Called when an ante starts.

    The Pillar's list and The Ox's hand are fixed here, for the whole ante."""
    boss_id, rng = choose_boss(store, state.ante, state.rng, state.boss_counts)
    counts = {**state.boss_counts, boss_id: state.boss_counts.get(boss_id, 0) + 1}
    state = replace(
        state,
        rng=rng,
        ante_boss=boss_id,
        boss_counts=counts,
        boss_rerolls_used=0,
        ante_played=(),
        ox_hand=None,
    )
    if boss_id == "the_ox":
        state = bosses.fix_ox_hand(state)
    return state


def voucher_rerolls_left(state: RunState) -> bool:
    """Director's Cut allows one paid reroll per ante; Retcon allows unlimited paid rerolls."""
    if "retcon" in state.vouchers:
        return True
    if "directors_cut" not in state.vouchers:
        return False
    return state.boss_rerolls_used < DIRECTORS_CUT_ROLLS_PER_ANTE


def can_reroll_boss(state: RunState) -> bool:
    """A paid boss reroll is offered before the boss blind, when a voucher allows it."""
    return (
        state.phase is Phase.BLIND_SELECT
        and state.next_blind is BlindKind.BOSS
        and state.ante_boss is not None
        and voucher_rerolls_left(state)
        and state.money >= REROLL_COST
    )


def reroll_boss(state: RunState, store: ContentStore, *, paid: bool) -> RunState:
    """Replace the upcoming boss with a new draw. `paid` is a voucher reroll: it costs $10 and
    counts toward the ante's limit. A Boss Tag reroll is free and does not count."""
    if state.ante_boss is None:
        raise ValueError("no boss is set for this ante")
    boss_id, rng = choose_boss(store, state.ante, state.rng, state.boss_counts)
    counts = {**state.boss_counts, boss_id: state.boss_counts.get(boss_id, 0) + 1}
    state = replace(
        state,
        rng=rng,
        ante_boss=boss_id,
        boss_counts=counts,
        boss_rerolls_used=state.boss_rerolls_used + (1 if paid else 0),
        money=state.money - (REROLL_COST if paid else 0),
        ox_hand=None,
    )
    if boss_id == "the_ox":
        state = bosses.fix_ox_hand(state)
    return state


def boss_line(blind: BlindDef) -> str:
    """One line for the CLI: name, score multiple, reward and the effect text."""
    score = f"{blind.chips_multiplier:g}x base"
    return f"{blind.name} ({score}, ${blind.reward}): {blind.description}"
