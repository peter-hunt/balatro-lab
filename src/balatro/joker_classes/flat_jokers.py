"""Joker classes for M4 family 1 (flat bonuses) and the passive rule jokers (hand size, discards,
rerolls, Pareidolia, Splash, Four Fingers, Shortcut, Smeared Joker). Registered with
@register_joker.

Numbers are class constants with the joker's text beside them (not YAML parameters).
"""
from __future__ import annotations

from dataclasses import replace
from typing import ClassVar

from balatro.cards import Card
from balatro.hands import EvalRules
from balatro.joker_classes.common import SMEARED_GROUPS
from balatro.jokers import Effect, JokerBase, JokerContext, PassiveMods, register_joker

# --- family 1: flat bonuses ----------------------------------------------------------------


@register_joker
class JokerStencil(JokerBase):
    """Joker Stencil: X1 Mult for each empty Joker slot. Joker Stencil included."""

    id: ClassVar[str] = "joker_stencil"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=ctx.empty_slots + 1)


@register_joker
class HalfJoker(JokerBase):
    """Half Joker: +20 Mult if played hand contains 3 or fewer cards."""

    id: ClassVar[str] = "half_joker"
    MAX_CARDS: ClassVar[int] = 3  # "3 or fewer cards"
    MULT: ClassVar[int] = 20  # "+20 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if len(played) <= self.MAX_CARDS:
            return Effect(mult=self.MULT)
        return None


@register_joker
class Banner(JokerBase):
    """Banner: +30 Chips for each remaining discard."""

    id: ClassVar[str] = "banner"
    CHIPS_PER_DISCARD: ClassVar[int] = 30  # "+30 Chips"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.discards_left > 0:
            return Effect(chips=self.CHIPS_PER_DISCARD * ctx.discards_left)
        return None


@register_joker
class MysticSummit(JokerBase):
    """Mystic Summit: +15 Mult when 0 discards remaining."""

    id: ClassVar[str] = "mystic_summit"
    MULT: ClassVar[int] = 15  # "+15 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.discards_left == 0:
            return Effect(mult=self.MULT)
        return None


@register_joker
class AbstractJoker(JokerBase):
    """Abstract Joker: +3 Mult for each Joker card (this one included)."""

    id: ClassVar[str] = "abstract_joker"
    MULT_PER_JOKER: ClassVar[int] = 3  # "+3 Mult for each Joker card"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.jokers:
            return Effect(mult=self.MULT_PER_JOKER * len(ctx.jokers))
        return None


@register_joker
class DriversLicense(JokerBase):
    """Driver's License: X3 Mult if you have at least 16 Enhanced cards in your full deck."""

    id: ClassVar[str] = "drivers_license"
    NEEDED: ClassVar[int] = 16  # "at least 16 Enhanced cards"
    X_MULT: ClassVar[float] = 3  # "X3 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        enhanced = sum(1 for card in ctx.full_deck if card.enhancement is not None)
        if enhanced >= self.NEEDED:
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class Bootstraps(JokerBase):
    """Bootstraps: +2 Mult for every $5 you have."""

    id: ClassVar[str] = "bootstraps"
    MULT_PER_5: ClassVar[int] = 2  # "+2 Mult for every $5"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        mult = self.MULT_PER_5 * (ctx.money // 5)
        if mult:
            return Effect(mult=mult)
        return None


@register_joker
class Stuntman(JokerBase):
    """Stuntman: +250 Chips, -2 hand size."""

    id: ClassVar[str] = "stuntman"
    CHIPS: ClassVar[int] = 250  # "+250 Chips"
    HAND_SIZE: ClassVar[int] = -2  # "-2 hand size"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(hand_size=self.HAND_SIZE)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=self.CHIPS)


@register_joker
class LoyaltyCard(JokerBase):
    """Loyalty Card: X4 Mult every 6 hands played (5 remaining). The counter holds the hands
    played since the last trigger; the sixth hand triggers and resets it."""

    id: ClassVar[str] = "loyalty_card"
    EVERY: ClassVar[int] = 6  # "every 6 hands played"
    X_MULT: ClassVar[float] = 4  # "X4 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if self.counter + 1 >= self.EVERY:
            return Effect(x_mult=self.X_MULT, reset=True)
        return Effect(counter=1)


# --- passive rule jokers --------------------------------------------------------------------


@register_joker
class Juggler(JokerBase):
    """Juggler: +1 hand size."""

    id: ClassVar[str] = "juggler"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(hand_size=1)


@register_joker
class Drunkard(JokerBase):
    """Drunkard: +1 discard each round."""

    id: ClassVar[str] = "drunkard"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(discards=1)


@register_joker
class MerryAndy(JokerBase):
    """Merry Andy: +3 discards each round, -1 hand size."""

    id: ClassVar[str] = "merry_andy"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(discards=3, hand_size=-1)


@register_joker
class Troubadour(JokerBase):
    """Troubadour: +2 hand size, -1 hand each round."""

    id: ClassVar[str] = "troubadour"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(hand_size=2, hands=-1)


@register_joker
class TurtleBean(JokerBase):
    """Turtle Bean: +5 hand size, reduces by 1 each round. The counter is the rounds ended; the
    joker is destroyed when its hand size reaches 0 (after the fifth round)."""

    id: ClassVar[str] = "turtle_bean"
    START: ClassVar[int] = 5  # "+5 hand size"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(hand_size=max(0, self.START - self.counter))

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return Effect(counter=1, destroy_self=self.counter + 1 >= self.START)


@register_joker
class ChaosTheClown(JokerBase):
    """Chaos the Clown: 1 free Reroll per shop."""

    id: ClassVar[str] = "chaos_the_clown"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(free_rerolls=1)


@register_joker
class Pareidolia(JokerBase):
    """Pareidolia: all cards are considered face cards."""

    id: ClassVar[str] = "pareidolia"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(pareidolia=True)


@register_joker
class Splash(JokerBase):
    """Splash: every played card counts in scoring."""

    id: ClassVar[str] = "splash"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(splash=True)


@register_joker
class FourFingers(JokerBase):
    """Four Fingers: all Flushes and Straights can be made with 4 cards."""

    id: ClassVar[str] = "four_fingers"
    LENGTH: ClassVar[int] = 4  # "with 4 cards"

    def modify_eval_rules(self, rules: EvalRules) -> EvalRules:
        return replace(rules, min_straight_len=self.LENGTH, min_flush_len=self.LENGTH)


@register_joker
class Shortcut(JokerBase):
    """Shortcut: allows Straights to be made with gaps of 1 rank."""

    id: ClassVar[str] = "shortcut"

    def modify_eval_rules(self, rules: EvalRules) -> EvalRules:
        return replace(rules, shortcut=True)


@register_joker
class SmearedJoker(JokerBase):
    """Smeared Joker: Hearts and Diamonds count as the same suit, Spades and Clubs count as the
    same suit. Detection uses the suit groups; suit-based jokers read the flag through the
    passive modifiers (`_is_suit`)."""

    id: ClassVar[str] = "smeared_joker"

    def modify_eval_rules(self, rules: EvalRules) -> EvalRules:
        return replace(rules, suit_groups=SMEARED_GROUPS)

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(smeared=True)
