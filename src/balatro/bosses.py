"""Boss blind rules, applied by the engine at each point the rule touches.

Rules follow the balatrowiki.org boss pages (checked 2026-12-04; see docs/boss_blinds.md).
Where the wiki is silent, the choice is noted on the function.

Hooks, in the order the engine calls them:
  start_round        once per blind: hands, discards, Amber Acorn's shuffle, Crimson Heart's pick
  hand_size_delta    part of the deal size (The Manacle)
  deal               each card drawn: debuffs (suits, faces, Pillar) and face-down (House,
                     Wheel, Mark, Fish)
  legal_play_sizes   which play sizes are legal (The Psychic)
  play_type_allowed  which hand types may be played (The Eye, The Mouth)
  scoring_levels     hand levels used for scoring this hand (The Flint)
  scoring_jokers     jokers that score this hand (Crimson Heart)
  after_play         money and levels after a hand (The Tooth, The Ox, The Arm) and bookkeeping
  hook_discards      cards The Hook discards after a hand
  draws_after_play   extra draws after a play or discard (The Serpent)

  forced_index       Cerulean Bell: the hand position every play and discard must include
  ensure_forced      Cerulean Bell: picks a new forced card when the old one left the hand
  joker_sold         Verdant Leaf: selling a Joker in the blind lifts the debuff

Every boss in blinds.yaml now has a rule. The engine lets a Joker be sold during a blind only
for Verdant Leaf (engine._playing_actions).
"""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from balatro.cards import Card
from balatro.content.registry import ContentStore
from balatro.enums import HandType, Rank, Suit
from balatro.rng import stream_key
from balatro.scoring import HandLevel

if TYPE_CHECKING:
    from balatro.jokers import JokerBase
    from balatro.state import RunState

SUIT_DEBUFFS: dict[str, Suit] = {
    "the_club": Suit.CLUBS,
    "the_goad": Suit.SPADES,
    "the_window": Suit.DIAMONDS,
    "the_head": Suit.HEARTS,
}
FACE_RANKS = frozenset({Rank.JACK, Rank.QUEEN, Rank.KING})
MOUTH_OR_EYE = {"the_eye", "the_mouth"}
FISH_DRAW_STREAM = "boss_draw"
SERPENT_MIN_DRAW = 3
HOOK_DISCARDS = 2
WHEEL_ODDS = 7  # The Wheel: each drawn card is face down with a 1 in 7 chance
ARM_STEP = 1


def boss_id(state: RunState) -> str | None:
    if state.round is None or state.round.boss_disabled:  # Luchador, Chicot: no boss effect
        return None
    return state.round.blind.boss_id


def plain(card: Card) -> Card:
    """The card as it is in the run's deck: no round-only flags."""
    return replace(card, debuffed=False, face_down=False)


def is_face(card: Card) -> bool:
    return not card.is_stone() and card.rank in FACE_RANKS


def _debuffed(state: RunState, card: Card, boss: str | None) -> bool:
    if boss == "verdant_leaf":  # every card, until a Joker is sold in this blind
        r = state.round
        return (
            r is not None
            and not r.verdant_cleared
            and not any(card is c for c in r.verdant_exempt)
        )
    if boss in SUIT_DEBUFFS:
        return not card.is_stone() and card.suit is SUIT_DEBUFFS[boss]
    if boss == "the_plant":
        return is_face(card)
    if boss == "the_pillar":
        return plain(card) in {plain(c) for c in state.ante_played}
    return False


def deal(
    state: RunState,
    cards: tuple[Card, ...],
    *,
    first_hand: bool,
    after_play: bool,
    odds_doubled: bool = False,
) -> tuple[tuple[Card, ...], RunState]:
    """Set debuffed and face_down on cards as they are drawn into the hand.

    `first_hand` is the deal at the start of the blind (The House). `after_play` marks draws
    that replace played cards (The Fish). The Wheel draws from the run's `boss_draw` stream (shared
    with no other boss, despite the FISH_DRAW_STREAM name); `odds_doubled` (Oops! All 6s) makes its
    1 in 7 a 2 in 7.
    """
    boss = boss_id(state)
    rng = state.rng
    wheel_winners = 2 if odds_doubled else 1
    out: list[Card] = []
    for card in cards:
        face_down = False
        if boss == "the_house" and first_hand:
            face_down = True
        if boss == "the_fish" and after_play:
            face_down = True
        if boss == "the_mark" and is_face(card):
            face_down = True
        if boss == "the_wheel":
            roll, rng = rng.draw_index(stream_key(FISH_DRAW_STREAM, ante=state.ante), WHEEL_ODDS)
            face_down = face_down or roll < wheel_winners
        out.append(replace(card, debuffed=_debuffed(state, card, boss), face_down=face_down))
    return tuple(out), replace(state, rng=rng)


def start_round(state: RunState, store: ContentStore) -> RunState:
    """Blind-start effects. Hand size and the card deal are handled by the engine."""
    boss = boss_id(state)
    if state.round is None:
        return state
    r = state.round
    if boss == "the_needle":
        r = replace(r, hands_left=1)
    if boss == "the_water":
        r = replace(r, discards_left=0)
    state = replace(state, round=r)
    if boss == "amber_acorn":
        # Flips and shuffles the jokers once, at the start of the blind (wiki, Amber Acorn).
        jokers, rng = state.rng.shuffle(stream_key("amber_acorn", ante=state.ante), state.jokers)
        state = replace(state, jokers=tuple(jokers), rng=rng)
    if boss == "crimson_heart":
        state = _pick_disabled_joker(state)
    return state


def hand_size_delta(boss: str | None) -> int:
    """The Manacle: hand size -1 for the blind."""
    return -1 if boss == "the_manacle" else 0


def void_play(state: RunState, hand_type: HandType, size: int) -> bool:
    """A play the blind forbids is allowed, but scores nothing (wiki: The Psychic, The Eye and
    The Mouth). The Psychic: any hand that is not exactly 5 cards. The Eye: a repeated hand type.
    The Mouth: any hand type other than the first one played this blind."""
    if boss_id(state) == "the_psychic" and size != 5:
        return True
    return not play_type_allowed(state, hand_type)


def play_type_allowed(state: RunState, hand_type: HandType) -> bool:
    """The Eye: no hand type may repeat within the blind. The Mouth: only one type all blind.
    A play that breaks this is a void play (see void_play)."""
    if state.round is None:
        return True
    played = state.round.hand_types
    boss = boss_id(state)
    if boss == "the_eye" and hand_type in played:
        return False
    if boss == "the_mouth" and played and hand_type != played[0]:
        return False
    return True


_DEBUFF_BOSSES = frozenset({*SUIT_DEBUFFS, "the_plant", "the_pillar", "verdant_leaf"})

# Boss blinds whose rules are not written yet (loader.py skips their effect keys). Empty: every
# boss in blinds.yaml has a rule.
NOT_IMPLEMENTED_BOSSES: frozenset[str] = frozenset()

CERULEAN_STREAM = "cerulean_bell"


def forced_index(state: RunState) -> int | None:
    """Cerulean Bell: the hand position of the forced card. None when no forced card is in hand
    (no such blind, or a state built by hand that has not picked one yet)."""
    if boss_id(state) != "cerulean_bell" or state.round is None or state.round.forced_card is None:
        return None
    target = state.round.forced_card
    for index, card in enumerate(state.round.hand):
        if plain(card) == target:
            return index
    return None


def ensure_forced(state: RunState) -> RunState:
    """Cerulean Bell: when no forced card is in hand (at the blind's deal, and after each play or
    discard), a random card of the hand is forced (wiki, Cerulean Bell). Drawn from the run's
    `cerulean_bell` stream. Only the card's identity is kept; the forced card stays selected until
    it leaves the hand."""
    if boss_id(state) != "cerulean_bell" or state.round is None or not state.round.hand:
        return state
    if forced_index(state) is not None:
        return state
    hand = state.round.hand
    index, rng = state.rng.draw_index(stream_key(CERULEAN_STREAM, ante=state.ante), len(hand))
    round_ = replace(state.round, forced_card=plain(hand[index]))
    return replace(state, rng=rng, round=round_)


def joker_sold(state: RunState) -> RunState:
    """Verdant Leaf: the first Joker sold in the blind lifts the debuff from every card in hand.
    Cards drawn later are dealt clear (see _debuffed)."""
    if boss_id(state) != "verdant_leaf" or state.round is None or state.round.verdant_cleared:
        return state
    hand = tuple(replace(card, debuffed=False) for card in state.round.hand)
    round_ = replace(state.round, verdant_cleared=True, hand=hand)
    return replace(state, round=round_)


def matador_triggered(
    state: RunState,
    store: ContentStore,
    played: tuple[Card, ...],
    hand_type: HandType,
    scoring_indices: tuple[int, ...] | None = None,
) -> bool:
    """Matador: the played hand triggered the Boss Blind's ability. Only blinds marked
    matador_compatible in blinds.yaml can trigger it. The Psychic, Eye and Mouth trigger on a void
    play; The Ox on its fixed hand; the debuffing blinds when a played card is debuffed; The Arm
    when the hand's level can drop (level 2 or up); The Flint on every hand. Verdant Leaf counts
    as a debuffing blind (a played card is debuffed until a Joker is sold; the wiki's trigger).
    A debuffing blind triggers only if a debuffed card scores (wiki: a debuffed kicker does not).
    Read before the hand is recorded (void_play needs the blind's earlier hand types)."""
    boss = boss_id(state)
    if boss is None or not store.blinds[boss].matador_compatible:
        return False
    if boss in {"the_psychic", "the_eye", "the_mouth"}:
        return void_play(state, hand_type, len(played))
    if boss == "the_ox":
        return state.ox_hand == hand_type
    if boss in _DEBUFF_BOSSES:
        scoring = range(len(played)) if scoring_indices is None else scoring_indices
        return any(played[i].debuffed for i in scoring)
    if boss == "the_arm":  # wiki, Matador: only when the hand's level can drop, i.e. level 2 or up
        return state.hand_levels[hand_type].level >= 2
    return boss == "the_flint"


def scoring_levels(state: RunState) -> dict[HandType, HandLevel]:
    """The Flint: base Chips and Mult are halved, rounded up (wiki). Applied to the hand levels
    the scoring uses. Chips and mult at higher levels are halved too (a choice; the wiki only
    gives level-1 examples)."""
    if boss_id(state) != "the_flint":
        return dict(state.hand_levels)
    return {
        ht: HandLevel(
            level=lvl.level,
            chips=-(-lvl.chips // 2),
            mult=-(-lvl.mult // 2),
        )
        for ht, lvl in state.hand_levels.items()
    }


def scoring_jokers(state: RunState, jokers: tuple[JokerBase, ...]) -> tuple[JokerBase, ...]:
    """Crimson Heart: the chosen joker does nothing for this hand."""
    if state.round is None or state.round.disabled_joker is None:
        return jokers
    index = state.round.disabled_joker
    return tuple(j.with_disabled() if i == index else j for i, j in enumerate(jokers))


def _pick_disabled_joker(state: RunState) -> RunState:
    """Choose the joker Crimson Heart disables for the next hand. It never repeats the same
    joker twice in a row unless it is the only joker (wiki, Crimson Heart)."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    n = len(state.jokers)
    if n == 0:
        return replace(state, round=replace(state.round, disabled_joker=None))
    previous = state.round.disabled_joker
    candidates = [i for i in range(n) if i != previous] or [0]
    index, rng = state.rng.draw_index(stream_key("crimson_heart", ante=state.ante), len(candidates))
    return replace(
        state,
        rng=rng,
        round=replace(state.round, disabled_joker=candidates[index]),
    )


def record_played(state: RunState, played: tuple[Card, ...], hand_type: HandType) -> RunState:
    """Bookkeeping after a hand: the Pillar's list, the run's hand counts, and the blind's types."""
    counts = dict(state.hand_play_counts)
    counts[hand_type] = counts.get(hand_type, 0) + 1
    ante_played = state.ante_played + tuple(plain(c) for c in played)
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    round_ = replace(state.round, hand_types=state.round.hand_types + (hand_type,))
    return replace(state, hand_play_counts=counts, ante_played=ante_played, round=round_)


def after_play(
    state: RunState, store: ContentStore, played: tuple[Card, ...], hand_type: HandType
) -> RunState:
    """Money and level effects after a hand is played: The Tooth, The Ox, The Arm, and Crimson
    Heart's pick for the next hand."""
    boss = boss_id(state)
    if boss == "the_tooth":
        state = replace(state, money=state.money - len(played))
    if boss == "the_ox" and state.ox_hand is not None and hand_type is state.ox_hand:
        state = replace(state, money=0)
    if boss == "the_arm":
        from balatro.consumables import shift_hand_level

        state = shift_hand_level(state, store, hand_type, -ARM_STEP)
    if boss == "crimson_heart":
        state = _pick_disabled_joker(state)
    return state


def hook_discards(state: RunState, hand: tuple[Card, ...]) -> tuple[tuple[int, ...], RunState]:
    """The Hook: discard 2 random cards from the hand after each hand played. The discards do not
    use a discard (wiki). Returns the hand positions to discard and the new rng state."""
    if boss_id(state) != "the_hook" or not hand:
        return (), state
    count = min(HOOK_DISCARDS, len(hand))
    positions = list(range(len(hand)))
    chosen: list[int] = []
    rng = state.rng
    for _ in range(count):
        index, rng = rng.draw_index(stream_key("hook", ante=state.ante), len(positions))
        chosen.append(positions.pop(index))
    return tuple(sorted(chosen)), replace(state, rng=rng)


def draws_after_play(state: RunState, refill: int) -> int:
    """The Serpent: always draw 3 cards after a play or discard. Decision (wiki silent on the
    minimum): draw the larger of 3 and the normal refill, so the hand never drops below its size
    because of the boss."""
    if boss_id(state) == "the_serpent":
        return max(SERPENT_MIN_DRAW, refill)
    return refill


def fix_ox_hand(state: RunState) -> RunState:
    """The Ox: fix the most played hand at the start of the ante (wiki). Ties are random (wiki,
    tagged [verify]). Counts all hand types, so a hand never played counts as zero."""
    counts = state.hand_play_counts
    best = max(counts.get(ht, 0) for ht in HandType)
    tied = [ht for ht in HandType if counts.get(ht, 0) == best]
    index, rng = state.rng.draw_index(stream_key("ox", ante=state.ante), len(tied))
    return replace(state, rng=rng, ox_hand=tied[index])
