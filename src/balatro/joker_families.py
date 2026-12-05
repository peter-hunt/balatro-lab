"""Joker classes for roadmap M4 families 1 to 4 (flat, hand-type, per-card, held-in-hand) and the
passive rule jokers (hand size, discards, rerolls, Pareidolia, Splash, and the detection rules
Four Fingers, Shortcut and Smeared Joker). Each class is registered with @register_joker.
Importing this module (from jokers.py) registers them.

Numbers are class constants, each with the joker's text beside it, as agreed for these families
(they are not YAML parameters). Suit checks go through `_is_suit`, so Wild cards count as every
suit and Smeared Joker merges the red and black suits.
"""
from __future__ import annotations

from dataclasses import replace
from typing import ClassVar

from balatro.cards import Card
from balatro.enums import HandType, Suit
from balatro.hands import EvalRules
from balatro.jokers import Effect, JokerBase, JokerContext, PassiveMods, register_joker

_RED = frozenset({Suit.HEARTS, Suit.DIAMONDS})
_SMEARED_GROUPS = (_RED, frozenset({Suit.SPADES, Suit.CLUBS}))


def _is_suit(ctx: JokerContext, card: Card, suit: Suit) -> bool:
    """Does this card count as `suit` for a suit-based joker? Stone cards count as no suit,
    Wild cards count as every suit, and under Smeared Joker a suit counts as its colour."""
    if card.is_stone():
        return False
    if card.enhancement == "wild" or card.suit is suit:
        return True
    return ctx.smeared and (card.suit in _RED) == (suit in _RED)


def _rank(card: Card) -> int | None:
    """Rank value (Ace 14), or None for a Stone card, which has no rank for these jokers."""
    return None if card.is_stone() else card.rank.value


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
        return replace(rules, suit_groups=_SMEARED_GROUPS)

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(smeared=True)


# --- family 2: hand-type bonuses ------------------------------------------------------------


class _ContainsHand(JokerBase):
    """Bonus while the played hand contains `hand` (a Pair in a Full House counts). EFFECT is
    the bonus, with its numbers written beside the subclass's text."""

    hand: ClassVar[HandType]
    EFFECT: ClassVar[Effect]

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if self.hand in ctx.contained:
            return self.EFFECT
        return None


@register_joker
class JollyJoker(_ContainsHand):
    """Jolly Joker: +8 Mult if played hand contains a Pair."""

    id: ClassVar[str] = "jolly_joker"
    hand = HandType.PAIR
    EFFECT = Effect(mult=8)


@register_joker
class ZanyJoker(_ContainsHand):
    """Zany Joker: +12 Mult if played hand contains a Three of a Kind."""

    id: ClassVar[str] = "zany_joker"
    hand = HandType.THREE_OF_A_KIND
    EFFECT = Effect(mult=12)


@register_joker
class MadJoker(_ContainsHand):
    """Mad Joker: +10 Mult if played hand contains a Two Pair."""

    id: ClassVar[str] = "mad_joker"
    hand = HandType.TWO_PAIR
    EFFECT = Effect(mult=10)


@register_joker
class CrazyJoker(_ContainsHand):
    """Crazy Joker: +12 Mult if played hand contains a Straight."""

    id: ClassVar[str] = "crazy_joker"
    hand = HandType.STRAIGHT
    EFFECT = Effect(mult=12)


@register_joker
class DrollJoker(_ContainsHand):
    """Droll Joker: +10 Mult if played hand contains a Flush."""

    id: ClassVar[str] = "droll_joker"
    hand = HandType.FLUSH
    EFFECT = Effect(mult=10)


@register_joker
class SlyJoker(_ContainsHand):
    """Sly Joker: +50 Chips if played hand contains a Pair."""

    id: ClassVar[str] = "sly_joker"
    hand = HandType.PAIR
    EFFECT = Effect(chips=50)


@register_joker
class WilyJoker(_ContainsHand):
    """Wily Joker: +100 Chips if played hand contains a Three of a Kind."""

    id: ClassVar[str] = "wily_joker"
    hand = HandType.THREE_OF_A_KIND
    EFFECT = Effect(chips=100)


@register_joker
class CleverJoker(_ContainsHand):
    """Clever Joker: +80 Chips if played hand contains a Two Pair."""

    id: ClassVar[str] = "clever_joker"
    hand = HandType.TWO_PAIR
    EFFECT = Effect(chips=80)


@register_joker
class DeviousJoker(_ContainsHand):
    """Devious Joker: +100 Chips if played hand contains a Straight."""

    id: ClassVar[str] = "devious_joker"
    hand = HandType.STRAIGHT
    EFFECT = Effect(chips=100)


@register_joker
class CraftyJoker(_ContainsHand):
    """Crafty Joker: +80 Chips if played hand contains a Flush."""

    id: ClassVar[str] = "crafty_joker"
    hand = HandType.FLUSH
    EFFECT = Effect(chips=80)


@register_joker
class TheDuo(_ContainsHand):
    """The Duo: X2 Mult if played hand contains a Pair."""

    id: ClassVar[str] = "the_duo"
    hand = HandType.PAIR
    EFFECT = Effect(x_mult=2)


@register_joker
class TheTrio(_ContainsHand):
    """The Trio: X3 Mult if played hand contains a Three of a Kind."""

    id: ClassVar[str] = "the_trio"
    hand = HandType.THREE_OF_A_KIND
    EFFECT = Effect(x_mult=3)


@register_joker
class TheFamily(_ContainsHand):
    """The Family: X4 Mult if played hand contains a Four of a Kind."""

    id: ClassVar[str] = "the_family"
    hand = HandType.FOUR_OF_A_KIND
    EFFECT = Effect(x_mult=4)


@register_joker
class TheOrder(_ContainsHand):
    """The Order: X3 Mult if played hand contains a Straight."""

    id: ClassVar[str] = "the_order"
    hand = HandType.STRAIGHT
    EFFECT = Effect(x_mult=3)


@register_joker
class TheTribe(_ContainsHand):
    """The Tribe: X2 Mult if played hand contains a Flush."""

    id: ClassVar[str] = "the_tribe"
    hand = HandType.FLUSH
    EFFECT = Effect(x_mult=2)


@register_joker
class CardSharp(JokerBase):
    """Card Sharp: X3 Mult if played poker hand has already been played this round."""

    id: ClassVar[str] = "card_sharp"
    X_MULT: ClassVar[float] = 3  # "X3 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.hand_type is not None and ctx.hand_type in ctx.round_hand_types:
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class Supernova(JokerBase):
    """Supernova: adds the number of times the poker hand has been played this run to Mult.
    The count includes the hand being played (ctx.hand_counts is set by the engine)."""

    id: ClassVar[str] = "supernova"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.hand_type is None:
            return None
        count = ctx.hand_counts.get(ctx.hand_type, 0)
        if count:
            return Effect(mult=count)
        return None


@register_joker
class FlowerPot(JokerBase):
    """Flower Pot: X3 Mult if poker hand contains a Diamond card, Club card, Heart card, and
    Spade card. Counted over the scoring cards; a Wild card counts as each suit."""

    id: ClassVar[str] = "flower_pot"
    X_MULT: ClassVar[float] = 3  # "X3 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if all(any(_is_suit(ctx, card, suit) for card in scoring_cards) for suit in Suit):
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class SeeingDouble(JokerBase):
    """Seeing Double: X2 Mult if played hand has a scoring Club card and a scoring card of any
    other suit. A Wild card can be the other suit; a Smeared Spade is not "another suit" to a
    Club."""

    id: ClassVar[str] = "seeing_double"
    X_MULT: ClassVar[float] = 2  # "X2 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        for i, club in enumerate(scoring_cards):
            if not _is_suit(ctx, club, Suit.CLUBS):
                continue
            for j, other in enumerate(scoring_cards):
                if i != j and _is_other_suit(ctx, other):
                    return Effect(x_mult=self.X_MULT)
        return None


def _is_other_suit(ctx: JokerContext, card: Card) -> bool:
    """A card that is not a Club: a Wild card (any suit), or a card whose suit is not Clubs."""
    if card.is_stone():
        return False
    if card.enhancement == "wild":
        return True
    return not _is_suit(ctx, card, Suit.CLUBS)


# --- family 3: per-card bonuses (on each scoring card) --------------------------------------


class _SuitBonus(JokerBase):
    """Played cards of one suit give EFFECT when scored."""

    suit: ClassVar[Suit]
    EFFECT: ClassVar[Effect]

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if _is_suit(ctx, card, self.suit):
            return self.EFFECT
        return None


@register_joker
class GreedyJoker(_SuitBonus):
    """Greedy Joker: Played cards with Diamond suit give +3 Mult when scored."""

    id: ClassVar[str] = "greedy_joker"
    suit = Suit.DIAMONDS
    EFFECT = Effect(mult=3)


@register_joker
class LustyJoker(_SuitBonus):
    """Lusty Joker: Played cards with Heart suit give +3 Mult when scored."""

    id: ClassVar[str] = "lusty_joker"
    suit = Suit.HEARTS
    EFFECT = Effect(mult=3)


@register_joker
class WrathfulJoker(_SuitBonus):
    """Wrathful Joker: Played cards with Spade suit give +3 Mult when scored."""

    id: ClassVar[str] = "wrathful_joker"
    suit = Suit.SPADES
    EFFECT = Effect(mult=3)


@register_joker
class GluttonousJoker(_SuitBonus):
    """Gluttonous Joker: Played cards with Club suit give +3 Mult when scored."""

    id: ClassVar[str] = "gluttonous_joker"
    suit = Suit.CLUBS
    EFFECT = Effect(mult=3)


@register_joker
class Arrowhead(_SuitBonus):
    """Arrowhead: Played cards with Spade suit give +50 Chips when scored."""

    id: ClassVar[str] = "arrowhead"
    suit = Suit.SPADES
    EFFECT = Effect(chips=50)


@register_joker
class OnyxAgate(_SuitBonus):
    """Onyx Agate: Played cards with Club suit give +7 Mult when scored."""

    id: ClassVar[str] = "onyx_agate"
    suit = Suit.CLUBS
    EFFECT = Effect(mult=7)


class _RankBonus(JokerBase):
    """Played cards of these ranks (Ace 14, face cards by value) give EFFECT when scored. A Stone
    card has no rank and never matches."""

    ranks: ClassVar[frozenset[int]]
    EFFECT: ClassVar[Effect]

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        rank = _rank(card)
        if rank is not None and rank in self.ranks:
            return self.EFFECT
        return None


@register_joker
class Fibonacci(_RankBonus):
    """Fibonacci: Each played Ace, 2, 3, 5, or 8 gives +8 Mult when scored."""

    id: ClassVar[str] = "fibonacci"
    ranks = frozenset({14, 2, 3, 5, 8})
    EFFECT = Effect(mult=8)


@register_joker
class EvenSteven(_RankBonus):
    """Even Steven: Played cards with even rank give +4 Mult when scored (10, 8, 6, 4, 2)."""

    id: ClassVar[str] = "even_steven"
    ranks = frozenset({10, 8, 6, 4, 2})
    EFFECT = Effect(mult=4)


@register_joker
class OddTodd(_RankBonus):
    """Odd Todd: Played cards with odd rank give +31 Chips when scored (A, 9, 7, 5, 3)."""

    id: ClassVar[str] = "odd_todd"
    ranks = frozenset({14, 9, 7, 5, 3})
    EFFECT = Effect(chips=31)


@register_joker
class Scholar(_RankBonus):
    """Scholar: Played Aces give +20 Chips and +4 Mult when scored."""

    id: ClassVar[str] = "scholar"
    ranks = frozenset({14})
    EFFECT = Effect(chips=20, mult=4)


@register_joker
class WalkieTalkie(_RankBonus):
    """Walkie Talkie: Each played 10 or 4 gives +10 Chips and +4 Mult when scored."""

    id: ClassVar[str] = "walkie_talkie"
    ranks = frozenset({10, 4})
    EFFECT = Effect(chips=10, mult=4)


@register_joker
class Triboulet(_RankBonus):
    """Triboulet: Played Kings and Queens each give X2 Mult when scored."""

    id: ClassVar[str] = "triboulet"
    ranks = frozenset({13, 12})
    EFFECT = Effect(x_mult=2)


class _FaceBonus(JokerBase):
    """Played face cards (J, Q, K; every card under Pareidolia) give EFFECT when scored."""

    EFFECT: ClassVar[Effect]

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if ctx.is_face(card):
            return self.EFFECT
        return None


@register_joker
class ScaryFace(_FaceBonus):
    """Scary Face: Played face cards give +30 Chips when scored."""

    id: ClassVar[str] = "scary_face"
    EFFECT = Effect(chips=30)


@register_joker
class SmileyFace(_FaceBonus):
    """Smiley Face: Played face cards give +5 Mult when scored."""

    id: ClassVar[str] = "smiley_face"
    EFFECT = Effect(mult=5)


@register_joker
class Photograph(JokerBase):
    """Photograph: First played face card gives X2 Mult when scored. "First" is the first scoring
    face card (scoring cards are in played order); when the engine does not pass the scoring
    cards, the played cards are used."""

    id: ClassVar[str] = "photograph"
    X_MULT: ClassVar[float] = 2  # "X2 Mult"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        pool = ctx.scoring or tuple(played)
        first = next((c for c in pool if ctx.is_face(c)), None)
        if first is card:
            return Effect(x_mult=self.X_MULT)
        return None


# --- family 4: held-in-hand bonuses ---------------------------------------------------------


@register_joker
class RaisedFist(JokerBase):
    """Raised Fist: Adds double the rank of lowest ranked card held in hand to Mult. The lowest
    card is the first one of that rank in hand order; Stone cards are left out."""

    id: ClassVar[str] = "raised_fist"
    MULT_PER_RANK: ClassVar[int] = 2  # "double the rank"

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        if card.is_stone():
            return None
        held = [c for c in (ctx.held or (card,)) if not c.is_stone()]
        if not held:
            return None
        lowest = min(c.rank.value for c in held)
        first = next(c for c in held if c.rank.value == lowest)
        if first is card:
            return Effect(mult=self.MULT_PER_RANK * lowest)
        return None


@register_joker
class Baron(JokerBase):
    """Baron: Each King held in hand gives X1.5 Mult."""

    id: ClassVar[str] = "baron"
    X_MULT: ClassVar[float] = 1.5  # "X1.5 Mult"

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        if _rank(card) == 13:
            return Effect(x_mult=self.X_MULT)
        return None


@register_joker
class ShootTheMoon(JokerBase):
    """Shoot the Moon: Each Queen held in hand gives +13 Mult."""

    id: ClassVar[str] = "shoot_the_moon"
    MULT: ClassVar[int] = 13  # "+13 Mult"

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        if _rank(card) == 12:
            return Effect(mult=self.MULT)
        return None


@register_joker
class Blackboard(JokerBase):
    """Blackboard: X3 Mult if all cards held in hand are Spades or Clubs. An empty hand counts
    (every card in it is black), and Wild cards are red or black as the suit check allows, so a
    Wild card in hand breaks it."""

    id: ClassVar[str] = "blackboard"
    X_MULT: ClassVar[float] = 3  # "X3 Mult"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if all(
            not (_is_suit(ctx, c, Suit.HEARTS) or _is_suit(ctx, c, Suit.DIAMONDS)) for c in ctx.held
        ):
            return Effect(x_mult=self.X_MULT)
        return None
