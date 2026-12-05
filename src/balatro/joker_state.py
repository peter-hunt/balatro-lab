"""Joker classes for roadmap M4 families 7 to 9: copiers beyond Blueprint and Brainstorm (Invisible
Joker), scaling state (Ride the Bus, Green Joker, Hologram, Vampire, Obelisk, Lucky Cat, Campfire,
Ramen, Ice Cream, Red Card, Flash Card, Constellation, Fortune Teller, Hit the Road, Glass Joker,
Steel Joker, Stone Joker, Throwback, Castle, Bull, Blue Joker, Erosion, Popcorn, Swashbuckler,
Wee Joker, Runner, Square Joker, Spare Trousers), and destruction and creation (Madness,
Ceremonial Dagger, Riff-Raff, Burglar, Vagabond, Sixth Sense, Seance, Superposition, Mr. Bones).

Each class is registered with @register_joker. Importing this module (from jokers.py) registers
them. Joker state lives on the instance counter (`JokerInstance.counter`): an integer, in units of
the joker's step where the text gives a fractional step (Obelisk, X0.2 per hand, counts hands).

Random picks (Tarots, Spectrals, Common jokers, Madness's target, Invisible Joker's copy) are seeded
draws, never a counter rotation. Tarots are drawn by the engine from the run's stream (the
RANDOM_TAROT sentinel). Hooks read their picks from the group seed (joker_chance.py: `roll` and
`raw`). See docs/mechanism_questions.md, the "Wiki checked 2026-12-06 (mechanics pass, B)" section.

Lucky Cat (`on_lucky_trigger`) and Vampire (`strip_enhancements`) are wired through scoring.py.
Gaps, to wire elsewhere: Diet Cola and Luchador are not registered (tags and boss disabling are
other milestones); Mr. Bones is a rule in `prevent_death`, called by the engine's loss path.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, ClassVar

from balatro import joker_chance  # a module import: joker_chance and this module import each other
from balatro.cards import Card
from balatro.enums import HandType, Rank, Suit
from balatro.jokers import (
    JOKER_CLASSES,
    NEGATIVE,
    RANDOM_TAROT,
    Effect,
    JokerBase,
    JokerContext,
    JokerInstance,
    is_debuffed,
    joker_slots_total,
    joker_slots_used,
    register_joker,
)
from balatro.rng import keyed_value

if TYPE_CHECKING:  # the engine's types; imported only for annotations (avoids an import cycle)
    from balatro.content.registry import ContentStore
    from balatro.state import RunState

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
    """One Spectral, uniform over SPECTRAL_POOL, from the group's seed (joker_chance.roll)."""
    return SPECTRAL_POOL[joker_chance.roll(joker, ctx, event, len(SPECTRAL_POOL))]


def _own_slot(joker: JokerBase, ctx: JokerContext) -> int | None:
    """This joker's slot in ctx.jokers, found by identity. Copies (a copier's own state) are not
    found, since their instance is a new object."""
    for slot, inst in enumerate(ctx.jokers):
        if inst is joker.instance:
            return slot
    return None


def _majority_suit(cards: Sequence[Card]) -> Suit:
    """The suit most cards in the deck have. Ties go to the earlier suit in enum order. Stands in
    for Castle's round-based random suit (the RNG pick is a gap)."""
    counts: Counter[Suit] = Counter(c.suit for c in cards if not c.is_stone())
    if not counts:
        return Suit.SPADES
    order = list(Suit)
    return max(order, key=lambda s: (counts[s], -order.index(s)))


# --- family 7: copiers ------------------------------------------------------------------------


def duplicate_on_sell(state: RunState, store: ContentStore, sold: JokerInstance) -> RunState:
    """Invisible Joker: sold after 2 rounds, it duplicates a random joker (wiki: "Duplicate a
    random Joker"). `state` is the state after the sale, so the sold joker is not in the pool.
    The pick is one seed from the effect stream (joker_chance.next_seed) and a keyed roll, like
    the hooks. The copy keeps the source's counter, edition (Negative removed), stickers and sell
    bonus; a copy of an Invisible Joker starts its own counter at 0. Nothing happens with no room
    or no joker."""
    if sold.id != "invisible_joker" or sold.counter < 2 or not state.jokers:
        return state
    if joker_slots_used(state.jokers) >= joker_slots_total(state.rules.joker_slots, state.jokers):
        return state
    seed, rng = joker_chance.next_seed(state.rng, state.ante)
    state = replace(state, rng=rng)
    source = state.jokers[keyed_value(seed, "invisible_copy") % len(state.jokers)]
    copy = replace(
        source,
        edition="base" if source.edition == NEGATIVE else source.edition,
        counter=0 if source.id == "invisible_joker" else source.counter,
    )
    return replace(state, jokers=state.jokers + (copy,))


def prevent_death(state: RunState, store: ContentStore) -> RunState:
    """Mr. Bones: the engine calls this when a round is lost. A live Mr. Bones saves the round if
    chips scored are at least 25% of the required chips: the round is won (chips set to the target)
    and Mr. Bones self-destructs (an Eternal one stays). Otherwise `state` is returned unchanged."""
    r = state.round
    if r is None or r.chips_scored * 4 < r.blind.target_chips:
        return state
    slot = next(
        (
            i
            for i, inst in enumerate(state.jokers)
            if inst.id == "mr_bones" and not is_debuffed(inst, store)
        ),
        None,
    )
    if slot is None:
        return state
    jokers = state.jokers
    if "eternal" not in jokers[slot].stickers:
        jokers = jokers[:slot] + jokers[slot + 1 :]
    return replace(state, jokers=jokers, round=replace(r, chips_scored=r.blind.target_chips))


@register_joker
class InvisibleJoker(JokerBase):
    """Invisible Joker: after 2 rounds, sell it to duplicate a random Joker (see
    `duplicate_on_sell`, which the engine calls when this joker is sold)."""

    id: ClassVar[str] = "invisible_joker"
    ROUNDS: ClassVar[int] = 2  # "(Currently 0/2)"

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        if self.counter < self.ROUNDS:
            return Effect(counter=1)
        return None


# --- family 8: scaling state ------------------------------------------------------------------


@register_joker
class RideTheBus(JokerBase):
    """Ride the Bus: gains +1 Mult per consecutive hand played without a scoring face card. A hand
    with a scoring face card resets it. The gain applies after the hand scores."""

    id: ClassVar[str] = "ride_the_bus"
    MULT_PER_HAND: ClassVar[int] = 1  # "gains <mult>+1 Mult</mult> per consecutive hand..."

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if any(ctx.is_face(card) for card in scoring_cards):
            return Effect(reset=True)
        return Effect(counter=self.MULT_PER_HAND)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=self.counter * self.MULT_PER_HAND)


@register_joker
class GreenJoker(JokerBase):
    """Green Joker: +1 Mult per hand played, -1 Mult per discard. Floors at +0 Mult."""

    id: ClassVar[str] = "green_joker"
    MULT_PER_HAND: ClassVar[int] = 1  # "<mult>+1 Mult</mult> per hand played"
    MULT_PER_DISCARD: ClassVar[int] = 1  # "<mult>-1 Mult</mult> per discard"

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(counter=self.MULT_PER_HAND)

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        if discarded and self.counter > 0:
            return Effect(counter=-self.MULT_PER_DISCARD)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=max(0, self.counter))


@register_joker
class Hologram(JokerBase):
    """Hologram: gains X0.25 Mult each time a playing card is added to the deck."""

    id: ClassVar[str] = "hologram"
    X_PER_CARD: ClassVar[float] = 0.25  # "gains <xmult>X0.25 Mult</xmult> every time..."

    def on_cards_added(self, ctx: JokerContext, count: int) -> Effect | None:
        return Effect(counter=count)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_CARD * self.counter)


@register_joker
class Vampire(JokerBase):
    """Vampire: gains X0.1 Mult per scoring enhanced card, and removes that card's enhancement.
    The enhancement is removed before the hand scores (wiki: Vampire), so it does not count for
    that hand. Debuffed cards are skipped. The counter gains after the hand; a copy strips too
    but its counter never changes."""

    id: ClassVar[str] = "vampire"
    X_PER_CARD: ClassVar[float] = 0.1  # "gains <xmult>X0.1 Mult</xmult> per scoring Enhanced card"

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        enhanced = sum(1 for c in scoring_cards if c.enhancement is not None and not c.debuffed)
        if enhanced:
            return Effect(counter=enhanced, strip_enhancements=True)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_CARD * self.counter)


@register_joker
class Obelisk(JokerBase):
    """Obelisk: gains X0.2 Mult per consecutive hand played without playing the most played hand
    type. A hand that is tied for most played counts as the most played one. The first hand of a
    run is not the most played, so it gains."""

    id: ClassVar[str] = "obelisk"
    X_PER_HAND: ClassVar[float] = 0.2  # "gains <xmult>X0.2 Mult</xmult> per consecutive hand..."

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        hand = ctx.hand_type
        if hand is None:
            return None
        before = dict(ctx.hand_counts)  # this hand is already counted; take it back out
        before[hand] = before.get(hand, 0) - 1
        top = max(before.values(), default=0)
        if top > 0 and before.get(hand, 0) == top:
            return Effect(reset=True)
        return Effect(counter=1)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_HAND * self.counter)


@register_joker
class LuckyCat(JokerBase):
    """Lucky Cat: gains X0.25 Mult each time a Lucky card successfully triggers. One activation of
    a Lucky card counts once, even if both its Mult and money chances succeed (wiki: Lucky Cat).
    The engine calls `on_lucky_trigger` (scoring.py)."""

    id: ClassVar[str] = "lucky_cat"
    X_PER_TRIGGER: ClassVar[float] = 0.25  # "gains <xmult>X0.25 Mult</xmult> every time..."

    def on_lucky_trigger(self, ctx: JokerContext, card: Card) -> Effect | None:
        return Effect(counter=1)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_TRIGGER * self.counter)


@register_joker
class Campfire(JokerBase):
    """Campfire: gains X0.25 Mult per card sold; resets when a Boss Blind is defeated. (Chicot's
    effect on the reset is unanswered; the reset is kept as the default.)"""

    id: ClassVar[str] = "campfire"
    X_PER_SALE: ClassVar[float] = 0.25  # "gains <xmult>X0.25 Mult</xmult> for each card sold"

    def on_sell(self, ctx: JokerContext, kind: str) -> Effect | None:
        return Effect(counter=1)

    def on_boss_defeated(self, ctx: JokerContext) -> Effect | None:
        return Effect(reset=True)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_SALE * self.counter)


@register_joker
class Ramen(JokerBase):
    """Ramen: X2 Mult, loses X0.01 per card discarded (Hook discards too), floors at X1, and
    self-destructs after 100 cards in total. The counter holds the total cards discarded."""

    id: ClassVar[str] = "ramen"
    START_X: ClassVar[float] = 2.0  # "<xmult>X2 Mult</xmult>"
    X_LOSS_PER_CARD: ClassVar[float] = 0.01  # "loses <xmult>X0.01 Mult</xmult> per card discarded"
    DESTROY_AFTER: ClassVar[int] = 100  # total cards discarded

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        n = len(discarded)
        if n == 0:
            return None
        return Effect(counter=n, destroy_self=self.counter + n >= self.DESTROY_AFTER)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=max(1.0, self.START_X - self.X_LOSS_PER_CARD * self.counter))


@register_joker
class IceCream(JokerBase):
    """Ice Cream: +100 Chips, -5 Chips per hand played. Self-destructs at 0 chips (checked once
    the hand has resolved)."""

    id: ClassVar[str] = "ice_cream"
    START_CHIPS: ClassVar[int] = 100  # "<chips>+100 Chips</chips>"
    LOSS_PER_HAND: ClassVar[int] = 5  # "<chips>-5 Chips</chips> for every hand played"

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(counter=-self.LOSS_PER_HAND)

    def on_hand_resolved(self, ctx: JokerContext, played: list[Card]) -> Effect | None:
        return Effect(destroy_self=self.START_CHIPS + self.counter <= 0)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=max(0, self.START_CHIPS + self.counter))


@register_joker
class RedCard(JokerBase):
    """Red Card: gains +3 Mult when any Booster Pack is skipped."""

    id: ClassVar[str] = "red_card"
    MULT_PER_SKIP: ClassVar[int] = 3  # "gains <mult>+3 Mult</mult> when a Booster Pack is skipped"

    def on_pack_skipped(self, ctx: JokerContext) -> Effect | None:
        return Effect(counter=self.MULT_PER_SKIP)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=self.counter)


@register_joker
class FlashCard(JokerBase):
    """Flash Card: gains +2 Mult per reroll in the shop."""

    id: ClassVar[str] = "flash_card"
    MULT_PER_REROLL: ClassVar[int] = 2  # "gains <mult>+2 Mult</mult> per reroll in the shop"

    def on_reroll(self, ctx: JokerContext) -> Effect | None:
        return Effect(counter=self.MULT_PER_REROLL)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=self.counter)


@register_joker
class Constellation(JokerBase):
    """Constellation: gains X0.1 Mult each time a Planet card is used."""

    id: ClassVar[str] = "constellation"
    X_PER_PLANET: ClassVar[float] = 0.1  # "gains <xmult>X0.1 Mult</xmult> every time a Planet..."

    def on_consumable_used(self, ctx: JokerContext, kind: str) -> Effect | None:
        if kind == "planet":
            return Effect(counter=1)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_PLANET * self.counter)


@register_joker
class FortuneTeller(JokerBase):
    """Fortune Teller: +1 Mult per Tarot card used this run."""

    id: ClassVar[str] = "fortune_teller"
    MULT_PER_TAROT: ClassVar[int] = 1  # "<mult>+1 Mult</mult> per Tarot card used this run"

    def on_consumable_used(self, ctx: JokerContext, kind: str) -> Effect | None:
        if kind == "tarot":
            return Effect(counter=self.MULT_PER_TAROT)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=self.counter)


@register_joker
class HitTheRoad(JokerBase):
    """Hit the Road: gains X0.5 Mult per Jack discarded this round; resets at the end of the
    round."""

    id: ClassVar[str] = "hit_the_road"
    X_PER_JACK: ClassVar[float] = 0.5  # "gains <xmult>X0.5 Mult</xmult> for every Jack discarded"

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        jacks = sum(1 for c in discarded if c.rank is Rank.JACK and not c.is_stone())
        if jacks:
            return Effect(counter=jacks)
        return None

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return Effect(reset=True)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_JACK * self.counter)


@register_joker
class GlassJoker(JokerBase):
    """Glass Joker: gains X0.75 Mult for every Glass card destroyed. The engine calls
    `on_card_destroyed` once for each Glass card that breaks after a hand (engine._break_glass)."""

    id: ClassVar[str] = "glass_joker"
    X_PER_BREAK: ClassVar[float] = 0.75  # "gains <xmult>X0.75 Mult</xmult> for every Glass Card..."

    def on_card_destroyed(self, ctx: JokerContext, card: Card) -> Effect | None:
        if card.enhancement == "glass":
            return Effect(counter=1)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_BREAK * self.counter)


@register_joker
class SteelJoker(JokerBase):
    """Steel Joker: X0.2 Mult for each Steel card in the full deck."""

    id: ClassVar[str] = "steel_joker"
    X_PER_CARD: ClassVar[float] = 0.2  # "Gives <xmult>X0.2 Mult</xmult> for each Steel Card"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        steel = sum(1 for c in ctx.full_deck if c.enhancement == "steel")
        return Effect(x_mult=1 + self.X_PER_CARD * steel)


@register_joker
class StoneJoker(JokerBase):
    """Stone Joker: +25 Chips for each Stone card in the full deck."""

    id: ClassVar[str] = "stone_joker"
    CHIPS_PER_CARD: ClassVar[int] = 25  # "Gives <chips>+25 Chips</chips> for each Stone Card"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        stone = sum(1 for c in ctx.full_deck if c.is_stone())
        return Effect(chips=self.CHIPS_PER_CARD * stone)


@register_joker
class Throwback(JokerBase):
    """Throwback: X0.25 Mult for each Blind skipped this run."""

    id: ClassVar[str] = "throwback"
    X_PER_SKIP: ClassVar[float] = 0.25  # "<xmult>X0.25 Mult</xmult> for each Blind skipped"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(x_mult=1 + self.X_PER_SKIP * ctx.blinds_skipped)


@register_joker
class Castle(JokerBase):
    """Castle: gains +3 Chips per discarded card of this round's suit. The suit is drawn at round
    start, weighted by the deck's suit composition (engine._castle_suit; wiki: "suit changes
    every round"). With no suited card in the deck it counts Spades."""

    id: ClassVar[str] = "castle"
    CHIPS_PER_CARD: ClassVar[int] = 3  # "gains <chips>+3 Chips</chips> per discarded [suit] card"

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        suit = ctx.round_suit if ctx.round_suit is not None else Suit.SPADES
        n = sum(1 for c in discarded if c.counts_as_suit(suit))
        if n:
            return Effect(counter=self.CHIPS_PER_CARD * n)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=self.counter)


@register_joker
class Bull(JokerBase):
    """Bull: +2 Chips for each $1 you have."""

    id: ClassVar[str] = "bull"
    CHIPS_PER_DOLLAR: ClassVar[int] = 2  # "<chips>+2 Chips</chips> for each $1 you have"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=self.CHIPS_PER_DOLLAR * max(0, ctx.money))


@register_joker
class BlueJoker(JokerBase):
    """Blue Joker: +2 Chips for each remaining card in the draw pile."""

    id: ClassVar[str] = "blue_joker"
    CHIPS_PER_CARD: ClassVar[int] = 2  # "<chips>+2 Chips</chips> for each remaining card in deck"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=self.CHIPS_PER_CARD * ctx.deck_remaining)


@register_joker
class Erosion(JokerBase):
    """Erosion: +4 Mult for each card below the starting deck size (52) in the full deck."""

    id: ClassVar[str] = "erosion"
    MULT_PER_CARD: ClassVar[int] = 4  # "<mult>+4 Mult</mult> for each card below"
    DECK_START: ClassVar[int] = 52  # the standard deck's size; decks that start smaller differ

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        below = max(0, self.DECK_START - len(ctx.full_deck))
        return Effect(mult=self.MULT_PER_CARD * below)


@register_joker
class Popcorn(JokerBase):
    """Popcorn: +20 Mult, -4 Mult per round played. Self-destructs when it reaches 0."""

    id: ClassVar[str] = "popcorn"
    START_MULT: ClassVar[int] = 20  # "<mult>+20 Mult</mult>"
    LOSS_PER_ROUND: ClassVar[int] = 4  # "<mult>-4 Mult</mult> per round played"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=max(0, self.START_MULT + self.counter))

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        left = self.START_MULT + self.counter - self.LOSS_PER_ROUND
        return Effect(counter=-self.LOSS_PER_ROUND, destroy_self=left <= 0)


@register_joker
class Swashbuckler(JokerBase):
    """Swashbuckler: adds the sell value of every other owned joker to Mult."""

    id: ClassVar[str] = "swashbuckler"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        total = sum(ctx.sell_values)
        slot = _own_slot(self, ctx)
        if slot is not None:
            total -= ctx.sell_values[slot]
        return Effect(mult=total)


@register_joker
class WeeJoker(JokerBase):
    """Wee Joker: gains +8 Chips each time a played 2 scores."""

    id: ClassVar[str] = "wee_joker"
    CHIPS_PER_TWO: ClassVar[int] = 8  # "gains <chips>+8 Chips</chips> when each played 2 is scored"

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if card.rank is Rank.TWO and not card.is_stone():
            return Effect(counter=1)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=self.CHIPS_PER_TWO * self.counter)


@register_joker
class Runner(JokerBase):
    """Runner: gains +15 Chips if the played hand contains a Straight."""

    id: ClassVar[str] = "runner"
    CHIPS_PER_STRAIGHT: ClassVar[int] = 15  # "Gains <chips>+15 Chips</chips> if ... Straight"

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if HandType.STRAIGHT in ctx.contained:
            return Effect(counter=self.CHIPS_PER_STRAIGHT)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=self.counter)


@register_joker
class SquareJoker(JokerBase):
    """Square Joker: gains +4 Chips if the played hand has exactly 4 cards."""

    id: ClassVar[str] = "square_joker"
    CHIPS_PER_HAND: ClassVar[int] = 4  # "gains <chips>+4 Chips</chips> if played hand has 4 cards"

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if len(played) == 4:
            return Effect(counter=self.CHIPS_PER_HAND)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(chips=self.counter)


@register_joker
class SpareTrousers(JokerBase):
    """Spare Trousers: gains +2 Mult if the played hand contains a Two Pair."""

    id: ClassVar[str] = "spare_trousers"
    MULT_PER_HAND: ClassVar[int] = 2  # "gains <mult>+2 Mult</mult> if hand contains a Two Pair"

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if HandType.TWO_PAIR in ctx.contained:
            return Effect(counter=self.MULT_PER_HAND)
        return None

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(mult=self.counter)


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
        pick = joker_chance.raw(self, ctx, "madness")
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
    is a uniform pick over the implemented Common jokers, from the blind-select group's seed."""

    id: ClassVar[str] = "riff_raff"
    CREATE: ClassVar[int] = 2  # "create 2 Common Jokers (Must have room)"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        pool = tuple(j for j in COMMON_JOKERS if j in JOKER_CLASSES)
        if not pool:
            return None
        picks = tuple(
            pool[joker_chance.roll(self, ctx, f"riff_raff|{i}", len(pool))]
            for i in range(self.CREATE)
        )
        return Effect(create_jokers=picks)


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
