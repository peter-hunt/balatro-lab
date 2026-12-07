"""Joker classes for M4 family 9: destruction and creation (Madness, Ceremonial Dagger, Riff-Raff,
Burglar, Vagabond, Sixth Sense, Seance, Superposition, Mr. Bones).

Split from scaling_jokers.py. Each class is registered with @register_joker; importing this module
(from jokers.py) registers them. Random picks (a Spectral, a Common joker) are seeded draws from the
group seed (random_jokers.py: `roll` and `raw`), never a counter rotation.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from balatro.cards import Card
from balatro.enums import HandType, Rank
from balatro.joker_classes import random_jokers
from balatro.joker_classes.scaling_jokers import (
    _own_slot,  # a module import: random_jokers and this module import each other
)
from balatro.jokers import (
    JOKER_CLASSES,
    RANDOM_TAROT,
    Effect,
    JokerBase,
    JokerContext,
    register_joker,
)

if TYPE_CHECKING:  # the engine's types; imported only for annotations (avoids an import cycle)
    pass

# Every Spectral except The Soul and Black Hole: those are found only in Booster Packs (wiki,
# Spectral Cards and Sixth Sense; Seance says the same). Each entry has equal weight.
SPECTRAL_POOL: tuple[str, ...] = (
    "familiar",
    "grim",
    "incantation",
    "talisman",
    "aura",
    "wraith",
    "sigil",
    "ouija",
    "ectoplasm",
    "immolate",
    "ankh",
    "deja_vu",
    "hex",
    "trance",
    "medium",
    "cryptid",
)
# Common jokers in jokers.yaml order. Riff-Raff only creates the ones that are implemented.
COMMON_JOKERS: tuple[str, ...] = (
    "joker",
    "greedy_joker",
    "lusty_joker",
    "wrathful_joker",
    "gluttonous_joker",
    "jolly_joker",
    "zany_joker",
    "mad_joker",
    "crazy_joker",
    "droll_joker",
    "sly_joker",
    "wily_joker",
    "clever_joker",
    "devious_joker",
    "crafty_joker",
    "half_joker",
    "banner",
    "mystic_summit",
    "raised_fist",
    "scary_face",
    "abstract_joker",
    "even_steven",
    "odd_todd",
    "scholar",
    "business_card",
    "ride_the_bus",
    "egg",
    "runner",
    "ice_cream",
    "splash",
    "blue_joker",
    "faceless_joker",
    "green_joker",
    "superposition",
    "to_do_list",
    "red_card",
    "square_joker",
    "riff_raff",
    "photograph",
    "reserved_parking",
    "mail_in_rebate",
    "hallucination",
    "fortune_teller",
    "juggler",
    "drunkard",
    "golden_joker",
    "popcorn",
    "walkie_talkie",
    "smiley_face",
    "golden_ticket",
    "swashbuckler",
    "hanging_chad",
    "shoot_the_moon",
)


def _random_spectral(joker: JokerBase, ctx: JokerContext, event: str) -> str:
    """One Spectral, uniform over SPECTRAL_POOL, from the group's seed (random_jokers.roll)."""
    return SPECTRAL_POOL[random_jokers.roll(joker, ctx, event, len(SPECTRAL_POOL))]


# --- family 9: destruction and creation -------------------------------------------------------


@register_joker
class Madness(JokerBase):
    """Madness: when a Small or Big Blind is selected, gains X0.5 Mult and destroys a random
    joker. Never on a Boss Blind. Cannot destroy itself or an Eternal joker (fire() enforces it).
    The target is "another Joker at random" (wiki, Madness): the roll is keyed by this joker in
    the blind-select group, and fire() takes it modulo the pool of eligible jokers."""

    id: ClassVar[str] = "madness"
    X_PER_BLIND: ClassVar[float] = 0.5  # "gain <xmult>X0.5 Mult</xmult> and destroy a random Joker"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        if ctx.is_boss:
            return None
        pick = random_jokers.raw(self, ctx, "madness")
        return Effect(counter=1, destroy_random=True, destroy_pick=pick)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_BLIND * self.counter)


@register_joker
class CeremonialDagger(JokerBase):
    """Ceremonial Dagger: when a Blind is selected, destroys the joker to its right and gains Mult
    equal to twice that joker's sell value. Nothing happens if it is rightmost or the target is
    Eternal. A copy (Blueprint) does nothing, since its slot is not known."""

    id: ClassVar[str] = "ceremonial_dagger"
    MULT_PER_SELL: ClassVar[int] = 2  # "permanently add double its sell value to this Mult"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        if self.is_copy:
            return None
        slot = _own_slot(self, ctx)
        if slot is None or slot + 1 >= len(ctx.jokers):
            return None
        target = ctx.jokers[slot + 1]
        if "eternal" in target.stickers:
            return None
        return Effect(counter=self.MULT_PER_SELL * ctx.sell_values[slot + 1], destroy_right=True)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=self.counter)


@register_joker
class RiffRaff(JokerBase):
    """Riff-Raff: when a Blind is selected, creates 2 Common Jokers (only if there is room). Each
    is a uniform pick over the implemented Common jokers, from the blind-select group's seed.
    Without Showman it skips jokers already owned (or picked a moment ago), and Cavendish or Gros
    Michel follow the run's extinction flag (wiki, Riff-Raff and Gros_Michel). An empty pool gives
    the plain Joker."""

    id: ClassVar[str] = "riff_raff"
    CREATE: ClassVar[int] = 2  # "create 2 Common Jokers (Must have room)"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        gated = "gros_michel" if ctx.gros_michel_extinct else "cavendish"
        base = tuple(j for j in COMMON_JOKERS if j in JOKER_CLASSES and j != gated)
        taken = {joker.id for joker in ctx.jokers}
        picks: list[str] = []
        for i in range(self.CREATE):
            pool = base if ctx.showman else tuple(j for j in base if j not in taken)
            roll = random_jokers.roll(self, ctx, f"riff_raff|{i}", len(pool)) if pool else 0
            pick = pool[roll] if pool else "joker"
            picks.append(pick)
            taken.add(pick)
        return Effect(create_jokers=tuple(picks))


@register_joker
class Burglar(JokerBase):
    """Burglar: when a Blind is selected, gains +3 Hands and loses all discards."""

    id: ClassVar[str] = "burglar"
    HANDS: ClassVar[int] = 3  # "gain +3 Hands and lose all discards"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        return Effect(hands_added=self.HANDS, discards_lost=True)


@register_joker
class Vagabond(JokerBase):
    """Vagabond: creates a Tarot card when a hand is played with $4 or less (the money at the
    start of the hand). The Tarot is drawn from the run's stream (RANDOM_TAROT)."""

    id: ClassVar[str] = "vagabond"
    MONEY_LIMIT: ClassVar[int] = 4  # "if hand is played with $4 or less"

    def on_hand_resolved(self, ctx: JokerContext, played: list[Card]) -> Effect | None:
        if ctx.money > self.MONEY_LIMIT:
            return None
        return Effect(create_consumables=(RANDOM_TAROT,), counter=1)


@register_joker
class SixthSense(JokerBase):
    """Sixth Sense: if the first hand of the round is a single 6, destroys it and creates a random
    Spectral (not The Soul or Black Hole). The wiki says the 6 is destroyed after scoring is
    complete, so it still scores; this matches the hook's timing."""

    id: ClassVar[str] = "sixth_sense"

    def on_hand_resolved(self, ctx: JokerContext, played: list[Card]) -> Effect | None:
        if ctx.round_hand_types or len(played) != 1:
            return None
        card = played[0]
        if card.rank is not Rank.SIX or card.is_stone():
            return None
        return Effect(
            destroy_cards=(card,),
            create_consumables=(_random_spectral(self, ctx, "sixth_sense"),),
            counter=1,
        )


@register_joker
class Seance(JokerBase):
    """Seance: if the played hand is a Straight Flush, creates a random Spectral (not The Soul or
    Black Hole), from the hand's seed."""

    id: ClassVar[str] = "seance"

    def on_hand_resolved(self, ctx: JokerContext, played: list[Card]) -> Effect | None:
        if ctx.hand_type is not HandType.STRAIGHT_FLUSH:
            return None
        return Effect(create_consumables=(_random_spectral(self, ctx, "seance"),), counter=1)


@register_joker
class Superposition(JokerBase):
    """Superposition: creates a Tarot if the played hand contains an Ace and a Straight."""

    id: ClassVar[str] = "superposition"

    def on_hand_resolved(self, ctx: JokerContext, played: list[Card]) -> Effect | None:
        if HandType.STRAIGHT not in ctx.contained:
            return None
        if not any(c.rank is Rank.ACE and not c.is_stone() for c in played):
            return None
        return Effect(create_consumables=(RANDOM_TAROT,), counter=1)


@register_joker
class MrBones(JokerBase):
    """Mr. Bones: prevents death at 25% of the required chips, then self-destructs. The rule is in
    `prevent_death`, which the engine's loss path calls; this class only makes it implemented."""

    id: ClassVar[str] = "mr_bones"
