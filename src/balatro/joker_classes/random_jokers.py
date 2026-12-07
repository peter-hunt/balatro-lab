"""Joker classes for roadmap M4 family 10 (probability) and the jokers that change cards or
create things at random (family 9 creation with chance, family 11 deck and card changes,
round-chosen suits and ranks). Each class is registered with @register_joker.

Randomness (the rules for every chance and random pick in this module):

- Hooks cannot advance the run's RNG. The engine draws one seed per group of hooks from the
  "effect" stream (`next_seed`, keyed by ante) and puts it in JokerContext.roll_seed. A group is
  one played hand, one blind selected, one round end, one discard, one opened pack, or one sold
  card. The seed is threaded back into RunState.rng, so a seed replays identically.
- Each roll inside a group is `keyed_value(seed, key)`, a pure function of the seed and a key.
  The key names the joker's slot, its id, the card position (`ctx.roll_tag`) and the event.
  Two copies of a joker, or a retrigger of the same card, therefore roll separately.
- `hit` is a "1 in N" chance. Oops! All 6s (`ctx.odds_doubled`) makes it "2 in N", for every
  chance here and for any other chance that calls `hit` (shop and pack agents may reuse it).
- `roll` is a uniform pick in [0, count), for random values such as Misprint's mult.

Reuse: a shop or pack hook that needs a chance can call `hit(joker, ctx, event, n)` from its own
JokerBase hook, or `next_seed(state.rng, state.ante)` to start a new group.
"""
from __future__ import annotations

from typing import ClassVar

from balatro.cards import Card
from balatro.enums import Rank, Suit
from balatro.jokers import (
    RANDOM_TAROT,
    Effect,
    JokerBase,
    JokerContext,
    PassiveMods,
    register_joker,
)
from balatro.rng import RngState, keyed_value, stream_key

EFFECT_STREAM = "effect"  # the run's stream for joker rolls (keyed by ante)
SUIT_ORDER: tuple[Suit, ...] = tuple(Suit)  # enum order; Ancient Joker and The Idol index it
RANK_ORDER: tuple[Rank, ...] = tuple(Rank)  # 2 to Ace
SEAL_IDS: tuple[str, ...] = ("gold", "red", "blue", "purple")  # seals.yaml


def next_seed(rng: RngState, ante: int) -> tuple[int, RngState]:
    """Draw the seed for one group of hooks from the effect stream. Returns (seed, new rng)."""
    return rng.draw_int(stream_key(EFFECT_STREAM, ante=ante), 0, 2**64 - 1)


def _raw(joker: JokerBase, ctx: JokerContext, event: str) -> int:
    return keyed_value(ctx.roll_seed, f"{joker.slot}|{joker.id}|{ctx.roll_tag}|{event}")


def hit(joker: JokerBase, ctx: JokerContext, event: str, n: int) -> bool:
    """A "1 in n" chance, read from the group's seed. Oops! All 6s makes it "2 in n"."""
    winners = 2 if ctx.odds_doubled else 1
    return _raw(joker, ctx, event) % n < winners


def roll(joker: JokerBase, ctx: JokerContext, event: str, count: int) -> int:
    """A uniform index in [0, count), read from the group's seed."""
    return _raw(joker, ctx, event) % count


def raw(joker: JokerBase, ctx: JokerContext, event: str) -> int:
    """The keyed 64-bit value itself, for a pick whose pool size is only known later (Madness
    passes it to `fire`, which takes `value % len(pool)`)."""
    return _raw(joker, ctx, event)


def _extinct(joker: JokerBase, ctx: JokerContext, odds: int) -> Effect | None:
    """End of round: the joker is destroyed on a "1 in odds" chance. Copies do not copy end-of-round
    effects (wiki: Blueprint and Brainstorm), so a copy never rolls."""
    if joker.is_copy:
        return None
    if hit(joker, ctx, "extinct", odds):
        return Effect(destroy_self=True, extinct=True)
    return None


# --- probability jokers ----------------------------------------------------------------------


@register_joker
class OopsAllSixes(JokerBase):
    """Oops! All 6s: doubles every listed probability. Read by `hit` through ctx.odds_doubled."""

    id: ClassVar[str] = "oops_all_6s"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(odds_doubled=True)


@register_joker
class Misprint(JokerBase):
    """Misprint: +0-23 Mult, a new random value each hand."""

    id: ClassVar[str] = "misprint"
    # "+0-23 Mult": a uniform value from 0 to 23 inclusive.
    MAX_MULT: ClassVar[int] = 23

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=roll(self, ctx, "misprint", self.MAX_MULT + 1))


@register_joker
class GrosMichel(JokerBase):
    """Gros Michel: +15 Mult. 1 in 6 chance it is destroyed at end of round."""

    id: ClassVar[str] = "gros_michel"
    MULT: ClassVar[int] = 15  # "+15 Mult"
    ODDS: ClassVar[int] = 6  # "1 in 6 chance this card is destroyed at end of round"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=self.MULT)

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return _extinct(self, ctx, self.ODDS)


@register_joker
class Cavendish(JokerBase):
    """Cavendish: X3 Mult. 1 in 1000 chance it is destroyed at end of round."""

    id: ClassVar[str] = "cavendish"
    X_MULT: ClassVar[float] = 3.0  # "X3 Mult"
    ODDS: ClassVar[int] = 1000  # "1 in 1000 chance this card is destroyed at end of round"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=self.X_MULT)

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return _extinct(self, ctx, self.ODDS)


@register_joker
class EightBall(JokerBase):
    """8 Ball: each played 8 has a 1 in 4 chance to create a Tarot when scored (must have room)."""

    id: ClassVar[str] = "eight_ball"
    ODDS: ClassVar[int] = 4  # "1 in 4 chance for each played 8"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if card.rank is Rank.EIGHT and not card.is_stone():
            if hit(self, ctx, "eight_ball", self.ODDS):
                return Effect(create_consumables=(RANDOM_TAROT,))
        return None


@register_joker
class Bloodstone(JokerBase):
    """Bloodstone: 1 in 2 chance for each played Heart to give X1.5 Mult when scored."""

    id: ClassVar[str] = "bloodstone"
    ODDS: ClassVar[int] = 2  # "1 in 2 chance"
    X_MULT: ClassVar[float] = 1.5  # "X1.5 Mult"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if card.counts_as_suit(Suit.HEARTS) and hit(self, ctx, "bloodstone", self.ODDS):
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class SpaceJoker(JokerBase):
    """Space Joker: 1 in 4 chance to upgrade the level of the played poker hand."""

    id: ClassVar[str] = "space_joker"
    ODDS: ClassVar[int] = 4  # "1 in 4 chance"

    def upgrades_played_hand(self, ctx: JokerContext) -> int:
        return 1 if hit(self, ctx, "space_joker", self.ODDS) else 0


@register_joker
class BusinessCard(JokerBase):
    """Business Card: each played face card has a 1 in 2 chance to give $2 when scored.
    (Its chance is here; the other money jokers are in round_end_jokers.py.)"""

    id: ClassVar[str] = "business_card"
    ODDS: ClassVar[int] = 2  # "1 in 2 chance"
    DOLLARS: ClassVar[int] = 2  # "$2"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if ctx.is_face(card) and hit(self, ctx, "business_card", self.ODDS):
            return Effect(money=self.DOLLARS)
        return None


@register_joker
class ReservedParking(JokerBase):
    """Reserved Parking: each face card held in hand has a 1 in 2 chance to give $1."""

    id: ClassVar[str] = "reserved_parking"
    ODDS: ClassVar[int] = 2  # "1 in 2 chance"
    DOLLARS: ClassVar[int] = 1  # "$1"

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        if ctx.is_face(card) and hit(self, ctx, "reserved_parking", self.ODDS):
            return Effect(money=self.DOLLARS)
        return None


@register_joker
class Hallucination(JokerBase):
    """Hallucination: 1 in 2 chance to create a Tarot when any Booster Pack is opened (must have
    room)."""

    id: ClassVar[str] = "hallucination"
    ODDS: ClassVar[int] = 2  # "1 in 2 chance"

    def on_pack_opened(self, ctx: JokerContext) -> Effect | None:
        if hit(self, ctx, "hallucination", self.ODDS):
            return Effect(create_consumables=(RANDOM_TAROT,))
        return None


# --- card changes ----------------------------------------------------------------------------


@register_joker
class MidasMask(JokerBase):
    """Midas Mask: all played face cards become Gold cards when scored. The change is permanent
    (the card stays Gold in the run's deck); see design.md section 13 and mechanism Q15."""

    id: ClassVar[str] = "midas_mask"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if ctx.is_face(card):
            return Effect(card_enhancement="gold")
        return None


@register_joker
class Hiker(JokerBase):
    """Hiker: every played card permanently gains +5 Chips when scored. The bonus is kept on the
    card in the run's deck and counts from its next scoring."""

    id: ClassVar[str] = "hiker"
    BONUS: ClassVar[int] = 5  # "+5 Chips"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        return Effect(card_bonus=self.BONUS)


@register_joker
class DNA(JokerBase):
    """DNA: if the first hand of the round has only 1 card, add a permanent copy of it to the
    deck and draw it into hand. The engine puts the copy on top of the draw pile, so the refill
    after the play draws it."""

    id: ClassVar[str] = "dna"

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if len(played) == 1 and not ctx.round_hand_types:
            return Effect(add_cards=(played[0],))
        return None


@register_joker
class MarbleJoker(JokerBase):
    """Marble Joker: adds one Stone card to the deck when the Blind is selected. The Stone card's
    hidden rank and suit are drawn at random (they show again if its enhancement changes)."""

    id: ClassVar[str] = "marble_joker"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        rank = RANK_ORDER[roll(self, ctx, "marble_rank", len(RANK_ORDER))]
        suit = SUIT_ORDER[roll(self, ctx, "marble_suit", len(SUIT_ORDER))]
        return Effect(add_cards=(Card(rank, suit, enhancement="stone"),))


@register_joker
class Certificate(JokerBase):
    """Certificate: when the round begins, add a playing card with a random rank, suit and seal to
    the hand. The card also stays in the run's deck."""

    id: ClassVar[str] = "certificate"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        rank = RANK_ORDER[roll(self, ctx, "certificate_rank", len(RANK_ORDER))]
        suit = SUIT_ORDER[roll(self, ctx, "certificate_suit", len(SUIT_ORDER))]
        seal = SEAL_IDS[roll(self, ctx, "certificate_seal", len(SEAL_IDS))]
        return Effect(add_to_hand=(Card(rank, suit, seal=seal),))


# --- round-chosen suits and ranks ------------------------------------------------------------
# Their state lives in the joker's counter (per run, like any scaling state). Ancient Joker
# stores suit index + 1; The Idol stores (suit index * 13 + rank index) + 1. Zero means not yet
# chosen. A copy reads its source's counter and never changes it.


def _suit_code(suit_index: int) -> int:
    return suit_index + 1


@register_joker
class AncientJoker(JokerBase):
    """Ancient Joker: each played card of one suit gives X1.5 Mult when scored. The suit is chosen
    evenly from the three suits it is not using, at the end of each round (mechanism Q17)."""

    id: ClassVar[str] = "ancient_joker"
    X_MULT: ClassVar[float] = 1.5  # "X1.5 Mult"

    def _suit_index(self) -> int | None:
        return self.counter - 1 if self.counter else None

    def _choose(self, ctx: JokerContext, event: str) -> Effect:
        current = self._suit_index()
        options = [i for i in range(len(SUIT_ORDER)) if i != current]
        chosen = options[roll(self, ctx, event, len(options))]
        return Effect(counter=_suit_code(chosen) - self.counter)

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        if self.is_copy or self.counter:
            return None
        return self._choose(ctx, "ancient_first")  # the first suit, when it is first owned

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        if self.is_copy:
            return None
        return self._choose(ctx, "ancient_round")

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        index = self._suit_index()
        if index is not None and card.counts_as_suit(SUIT_ORDER[index]):
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class TheIdol(JokerBase):
    """The Idol: each played card of one rank and suit gives X2 Mult when scored. The card is
    chosen at random from the run's deck (not Stone cards) at the end of each round (mechanism
    Q17)."""

    id: ClassVar[str] = "the_idol"
    X_MULT: ClassVar[float] = 2.0  # "X2 Mult"

    def _target(self) -> tuple[Rank, Suit] | None:
        if not self.counter:
            return None
        code = self.counter - 1
        return RANK_ORDER[code % len(RANK_ORDER)], SUIT_ORDER[code // len(RANK_ORDER)]

    def _choose(self, ctx: JokerContext, event: str) -> Effect | None:
        pool = [c for c in ctx.full_deck if not c.is_stone()]
        if not pool:
            return None
        card = pool[roll(self, ctx, event, len(pool))]
        code = SUIT_ORDER.index(card.suit) * len(RANK_ORDER) + RANK_ORDER.index(card.rank)
        return Effect(counter=_suit_code(code) - self.counter)

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        if self.is_copy or self.counter:
            return None
        return self._choose(ctx, "idol_first")

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        if self.is_copy:
            return None
        return self._choose(ctx, "idol_round")

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        target = self._target()
        if target is None or card.is_stone():
            return None
        rank, suit = target
        if card.rank is rank and card.counts_as_suit(suit):
            return Effect(x_mult=self.X_MULT)
        return None


# --- passive rules ---------------------------------------------------------------------------


@register_joker
class CreditCard(JokerBase):
    """Credit Card: go up to -$20 in debt. Each owned card adds $20 of floor (wiki: copies
    stack). The shop reads `credit_cards` from the passive modifiers (shop.can_pay); with none
    the floor is $0."""

    id: ClassVar[str] = "credit_card"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(credit_cards=1)


@register_joker
class Showman(JokerBase):
    """Showman: jokers, tarots, planets and spectrals may appear multiple times. The shop and the
    packs read `showman` from the passive modifiers."""

    id: ClassVar[str] = "showman"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(showman=True)
