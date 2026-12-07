"""Joker behavior and per-run joker state. Data (cost, rarity, effect key, params) lives in
data/jokers.yaml.

A joker is owned as a `JokerInstance`: an immutable record of its content id, its edition and
stickers, and its per-run state (a scaling counter, a sell bonus, rounds while Perishable). The
engine never mutates an instance. A hook can ask for a change through its Effect (`counter`,
`sell`); the engine applies those changes to the instances after the stage that ran the hook.

A joker's behavior is a `JokerBase` subclass. `bind_jokers` makes one behavior object per owned
joker, in slot order. Behavior objects carry the instance and the joker's data parameters, and
resolve copiers (Blueprint, Brainstorm). Subclasses override only the hooks they need. Defaults do
nothing.

Hooks return Effect values. scoring.py applies them in the wiki's activation order
(Guide: Activation Sequence, checked 2026-12-03):
  on_hand_played (before scoring) -> on_card_scored (interleaved with each scoring card)
  -> on_card_held (after the played cards) -> on_independent (last, after held cards).
Discards, blind selection and round end run their own hooks (see `fire`).
"""
from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import ClassVar, TypeVar

from balatro import screens
from balatro.cards import Card
from balatro.content.registry import ContentStore
from balatro.enums import HandType, Rank, Suit
from balatro.hands import EvalRules


@dataclass(frozen=True, slots=True)
class Effect:
    chips: float = 0
    mult: float = 0
    x_mult: float = 1.0
    money: int = 0
    # Changes to this joker's per-run state, applied by the engine after the stage.
    counter: int = 0  # added to the scaling counter (Ride the Bus, Green Joker, ...)
    sell: int = 0  # added to this joker's sell bonus (Egg, ...)
    reset: bool = False  # set the scaling counter to 0 (Campfire on a boss, ...); after counter
    sell_all: int = 0  # added to every owned joker's sell bonus (Gift Card)
    # World changes, applied by `fire` / the engine. Destruction skips Eternal jokers.
    destroy_self: bool = False  # Gros Michel, Cavendish, Mr. Bones, ...
    extinct: bool = False  # the destruction is a natural extinction (Gros Michel, Cavendish)
    destroy_right: bool = False  # Ceremonial Dagger
    destroy_random: bool = False  # Madness: a random other joker (never Eternal)
    destroy_pick: int = 0  # the roll that picks that joker: pool[destroy_pick % len(pool)]
    create_jokers: tuple[str, ...] = ()  # joker ids to create, each only if a slot is free
    create_consumables: tuple[str, ...] = ()  # consumable ids, each only if a slot is free
    # consumable ids added with no room check: a Negative copy takes no slot (Perkeo)
    negative_consumables: tuple[str, ...] = ()
    add_cards: tuple[Card, ...] = ()  # cards added to the run's deck (Marble, DNA, Hologram-ish)
    destroy_cards: tuple[Card, ...] = ()  # playing cards removed from the deck (Trading Card)
    upgrade_hand: HandType | None = None  # level this hand up by one (Burnt Joker)
    hands_added: int = 0  # added to the round's hands left (Burglar)
    discards_lost: bool = False  # the round's discards go to 0 (Burglar)
    # Permanent card changes for the card being scored (Hiker, Midas Mask). The engine keeps them
    # in the run's deck; they apply from the card's next scoring (Hiker) or now (Midas Mask).
    card_bonus: int = 0  # permanent chips added to the scored card (Hiker)
    card_enhancement: str | None = None  # the scored card becomes this enhancement (Midas Mask)
    add_to_hand: tuple[Card, ...] = ()  # cards added to the hand and the run's deck (Certificate)
    # The hand's scoring cards lose their enhancements before any of them scores (Vampire).
    strip_enhancements: bool = False


# create_consumables entry: one random Tarot, drawn by the engine when the item has room.
RANDOM_TAROT = "random:tarot"


@dataclass(frozen=True, slots=True)
class JokerContext:
    """Read-only snapshot passed to hooks. The first four fields are required; the rest default
    to "nothing happened", so tests and older call sites can build a context with four values.
    The engine fills them in (engine._joker_ctx and the scoring call in _play)."""

    hands_left: int
    discards_left: int
    ante: int
    joker_count: int
    # The hand being scored (on-played, scoring and independent hooks).
    hand_type: HandType | None = None  # the evaluated hand type
    contained: frozenset[HandType] = frozenset()  # every hand type the played cards contain
    is_final_hand: bool = False  # the last hand of the round (Dusk, Acrobat)
    hands_played_run: int = 0  # hands played this run, counting this one
    # run counts of each hand type, this hand included
    hand_counts: Mapping[HandType, int] = field(default_factory=dict)
    round_hand_types: frozenset[HandType] = frozenset()  # types played earlier this round
    # Rules and state.
    pareidolia: bool = False  # every card is a face card (Pareidolia)
    splash: bool = False  # every played card scores (Splash)
    empty_slots: int = 0  # joker slots free, not counting any joker that is held
    is_boss: bool = False  # the current blind is a boss blind
    money: int = 0
    jokers: tuple[JokerInstance, ...] = ()  # the owned jokers, in slot order
    sell_values: tuple[int, ...] = ()  # each owned joker's sell price, in slot order
    full_deck: tuple[Card, ...] = ()  # every card the run owns (for deck-counting jokers)
    # The card was destroyed by a Spectral card; Glass Joker misses these (wiki bug, Glass_cards).
    destroyed_by_spectral: bool = False
    showman: bool = False  # Showman is owned: created jokers may repeat
    gros_michel_extinct: bool = False  # Gros Michel is gone for the run, Cavendish may spawn
    deck_start_size: int = 52  # the run's starting deck size (Erosion)
    deck_remaining: int = 0  # cards left in the round's draw pile
    hand_size: int = 0  # cards dealt per round this round
    blinds_skipped: int = 0  # Small and Big Blinds skipped this run (Throwback)
    discards_used: int = 0  # discard actions this round, this one included (Trading Card, Burnt)
    # True in on_discard when the discards are The Hook's forced ones (not a player discard).
    forced_discard: bool = False
    round_rank: Rank | None = None  # Mail-In Rebate's rank this round (chosen at round start)
    round_hand: HandType | None = None  # To Do List's poker hand this round (chosen at round start)
    boss_triggered: bool = False  # the played hand triggered the boss blind's ability (Matador)
    smeared: bool = False  # Hearts and Diamonds, Spades and Clubs share a suit (Smeared Joker)
    # Cards still held in hand after the play (on-held jokers such as Blackboard).
    held: tuple[Card, ...] = ()
    # The scoring cards of the hand being played (Photograph). Empty when not given.
    scoring: tuple[Card, ...] = ()
    # Probability (random_jokers.py). Oops! All 6s doubles every "1 in N" chance.
    odds_doubled: bool = False
    # Per-group roll seed, drawn by the engine from the effect stream (random_jokers.next_seed).
    roll_seed: int = 0
    # Which card the hook is for inside one hand: "p<index>r<repeat>" (played) or
    # "h<index>r<repeat>" (held); empty for hooks that are not per card.
    roll_tag: str = ""
    # Rarity of each owned joker, in slot order ("common", "uncommon", ...). Filled from the
    # content store by the engine (Baseball Card counts the Uncommon ones).
    owned_rarities: tuple[str, ...] = ()
    # Consumable ids held now, in slot order (Perkeo copies one at the end of the shop).
    consumables: tuple[str, ...] = ()
    # Unique Planet cards used this run (Satellite pays $1 each at round end).
    planets_used: int = 0
    # Castle's suit this round (chosen at round start; None without Castle).
    round_suit: Suit | None = None

    def is_face(self, card: Card) -> bool:
        """Face cards are J, Q, K; with Pareidolia every card is one. Stone cards count only
        under Pareidolia (they have no rank for face checks otherwise)."""
        if self.pareidolia:
            return True
        return not card.is_stone() and card.rank.value >= 11


@dataclass(frozen=True, slots=True)
class JokerInstance:
    """One owned joker: content id, per-copy modifiers and per-run state. Immutable."""

    id: str  # id in data/jokers.yaml
    edition: str = "base"  # editions.yaml id
    stickers: tuple[str, ...] = ()  # stickers.yaml ids
    perish_rounds: int = 0  # rounds this copy has been around while Perishable
    counter: int = 0  # per-run scaling state; 0 until a joker that scales uses it
    sell_bonus: int = 0  # dollars added to the sell price (grows for Egg-like jokers)


# (slot, counter change, sell bonus change, reset) for one joker, from one hook's Effect.
Update = tuple[int, int, int, bool]


class JokerBase:
    """Behavior of one owned joker. `instance` is its state; `params` are its data parameters
    (params in jokers.yaml, empty when the joker has none)."""

    id: ClassVar[str]  # must match the joker's id in data/jokers.yaml
    # Copiers only: "right" copies the joker to the right (Blueprint), "leftmost" the leftmost
    # joker (Brainstorm). See bind_jokers.
    copies: ClassVar[str | None] = None

    def __init__(
        self,
        instance: JokerInstance | None = None,
        params: Mapping[str, float] | None = None,
        *,
        is_copy: bool = False,
    ) -> None:
        self.instance = instance if instance is not None else JokerInstance(id=self.id)
        self.params: dict[str, float] = dict(params) if params else {}
        self.is_copy = is_copy  # a copy's own state does not change (it reads its source)
        self.disabled = False  # Crimson Heart: does nothing for the next hand
        self.slot = 0  # position in the joker row; set by bind_jokers (keys joker rolls)

    @property
    def edition(self) -> str:
        return self.instance.edition

    @property
    def stickers(self) -> tuple[str, ...]:
        return self.instance.stickers

    @property
    def perish_rounds(self) -> int:
        return self.instance.perish_rounds

    @property
    def counter(self) -> int:
        return self.instance.counter

    def with_disabled(self) -> JokerBase:
        """A copy of this behavior that does nothing (Crimson Heart's choice for a hand)."""
        clone = copy.copy(self)
        clone.disabled = True
        return clone

    def modify_eval_rules(self, rules: EvalRules) -> EvalRules:
        """Change hand detection (Four Fingers, Shortcut, Smeared). Applied in slot order."""
        return rules

    def on_hand_played(
        self,
        ctx: JokerContext,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> Effect | None:
        """On-played effects: called once per played hand, before any card scores.

        Examples: Green Joker's scaling, DNA, To Do List. Per-card effects belong in
        on_card_scored instead.
        """
        return None

    def on_independent(
        self,
        ctx: JokerContext,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> Effect | None:
        """Independent effects: called once per played hand, after held-in-hand cards.

        Examples: Joker (+4 Mult), Fortune Teller, The Duo, Blackboard. Not repeated by
        retriggers.
        """
        return None

    def on_card_scored(
        self,
        ctx: JokerContext,
        card: Card,
        played: list[Card],
    ) -> Effect | None:
        """Called once per scoring card, interleaved with that card's own effects.

        Runs in slot order for each card, before the next card.
        """
        return None

    def on_card_held(self, ctx: JokerContext, card: Card) -> Effect | None:
        """Called once per card held in hand, after the played hand, in hand order."""
        return None

    def on_lucky_trigger(self, ctx: JokerContext, card: Card) -> Effect | None:
        """A Lucky card scored and at least one of its chances succeeded. Called once per card
        activation (a Mult and a money success on the same activation count once). Lucky Cat.
        Its counter change applies after the hand, like other scaling state."""
        return None

    def held_retriggers(self, ctx: JokerContext, card: Card) -> int:
        """Extra times a held card repeats its held effects (Mime). Default: none."""
        return 0

    def retriggers(
        self,
        ctx: JokerContext,
        card: Card,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> int:
        """Extra times this scoring card repeats its scoring effects. Default: none.

        A repeat runs the card's chips, enhancement, edition, seal money and per-card joker
        hooks again. Retriggers from several sources add (Hanging Chad + Red Seal = 2 + 1).
        """
        return 0

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        """Once per discard action, with the cards discarded (Faceless Joker, Trading Card)."""
        return None

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        """When a blind is selected to play (not when it is skipped). Ceremonial Dagger."""
        return None

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        """When a blind is beaten, in the cash-out. Egg, Golden Joker."""
        return None

    # --- passive modifiers and events -------------------------------------------------------

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        """Standing rule changes while owned: hand size, hands, discards, free rerolls, and the
        Pareidolia and Splash flags. Read at the start of every round and in the shop."""
        return None

    def on_consumable_used(self, ctx: JokerContext, kind: str) -> Effect | None:
        """A Tarot, Planet or Spectral was used ("tarot" | "planet" | "spectral"). Fortune Teller,
        Constellation."""
        return None

    def on_pack_skipped(self, ctx: JokerContext) -> Effect | None:
        """A booster pack was skipped. Red Card."""
        return None

    def on_reroll(self, ctx: JokerContext) -> Effect | None:
        """The shop was rerolled. Flash Card."""
        return None

    def on_sell(self, ctx: JokerContext, kind: str) -> Effect | None:
        """A card was sold ("joker" | "consumable"). Campfire."""
        return None

    def on_shop_leave(self, ctx: JokerContext) -> Effect | None:
        """The shop was left (LeaveShop). Perkeo copies a consumable here."""
        return None

    def on_boss_defeated(self, ctx: JokerContext) -> Effect | None:
        """A Boss Blind was beaten. Campfire resets; Obelisk and Hit the Road look elsewhere."""
        return None

    def on_card_destroyed(self, ctx: JokerContext, card: Card) -> Effect | None:
        """A playing card was destroyed (Glass Card breaking, Hanging Chad style effects)."""
        return None

    def on_hand_resolved(self, ctx: JokerContext, played: list[Card]) -> Effect | None:
        """After a hand is scored and its state changes are applied. World changes that scoring
        cannot carry go here: creating a consumable or destroying the played card (Sixth Sense,
        Seance, Superposition, Vagabond, Ice Cream). `ctx` is the context the hand was scored in."""
        return None

    def on_cards_added(self, ctx: JokerContext, count: int) -> Effect | None:
        """`count` playing cards were added to the run's deck. Hologram."""
        return None

    def on_pack_opened(self, ctx: JokerContext) -> Effect | None:
        """A booster pack was opened. Hallucination."""
        return None

    def upgrades_played_hand(self, ctx: JokerContext) -> int:
        """Levels the played hand gains before it scores (Space Joker). Read once per hand,
        before scoring, so the hand scores at its new level."""
        return 0


@dataclass(frozen=True, slots=True)
class PassiveMods:
    """Standing changes from owned jokers. Summed over every joker that has `passive`."""

    hand_size: int = 0
    hands: int = 0
    discards: int = 0
    free_rerolls: int = 0
    pareidolia: bool = False
    splash: bool = False
    smeared: bool = False
    # Probability and shop rules (random_jokers.py). The flags do not stack (several owners are
    # the same as one). Credit Card is a count: each card adds its own -$20 of debt.
    odds_doubled: bool = False  # Oops! All 6s: every "1 in N" chance is "2 in N"
    credit_cards: int = 0  # Credit Card: each owned card lets you go $20 further into debt
    showman: bool = False  # Showman: jokers, tarots, planets and spectrals may repeat (shop/packs)
    astronomer: bool = False  # Astronomer: Planet cards and Celestial packs cost $0 in the shop
    bosses_disabled: bool = False  # Chicot: every Boss Blind's effect is off (special_jokers)

    def __add__(self, other: PassiveMods) -> PassiveMods:
        return PassiveMods(
            hand_size=self.hand_size + other.hand_size,
            hands=self.hands + other.hands,
            discards=self.discards + other.discards,
            free_rerolls=self.free_rerolls + other.free_rerolls,
            pareidolia=self.pareidolia or other.pareidolia,
            splash=self.splash or other.splash,
            smeared=self.smeared or other.smeared,
            odds_doubled=self.odds_doubled or other.odds_doubled,
            credit_cards=self.credit_cards + other.credit_cards,
            showman=self.showman or other.showman,
            astronomer=self.astronomer or other.astronomer,
            bosses_disabled=self.bosses_disabled or other.bosses_disabled,
        )


def passive_total(jokers: Sequence[JokerBase], ctx: JokerContext) -> PassiveMods:
    """The sum of every live joker's passive modifiers (debuffed and disabled jokers excluded
    by the caller through `jokers`)."""
    total = PassiveMods()
    for joker in jokers:
        mods = joker.passive(ctx)
        if mods is not None:
            total = total + mods
    return total


def owned_passive(instances: Sequence[JokerInstance], store: ContentStore) -> PassiveMods:
    """Standing modifiers of the owned jokers, for the shop and the start of a blind: binds each
    joker, leaves out the debuffed ones, and sums their passive. Hooks here read no round state."""
    ctx = JokerContext(
        hands_left=0,
        discards_left=0,
        ante=0,
        joker_count=len(instances),
        jokers=tuple(instances),
    )
    implemented = [j for j in instances if j.id in JOKER_CLASSES]  # unwritten ids have no effect
    return passive_total(active_jokers(bind_jokers(implemented, store), store), ctx)


JOKER_CLASSES: dict[str, type[JokerBase]] = {}


J = TypeVar("J", bound=JokerBase)


def register_joker(cls: type[J]) -> type[J]:
    """Class decorator. Registers the class under its `id`. Data effect keys must match."""
    if cls.id in JOKER_CLASSES:
        raise ValueError(f"joker id {cls.id!r} registered twice")
    JOKER_CLASSES[cls.id] = cls
    return cls


def make_joker(
    joker_id: str, edition: str = "base", stickers: tuple[str, ...] = ()
) -> JokerInstance:
    """A new owned joker with this edition and these stickers. Its state starts at zero.
    Raises KeyError if no code implements it yet. Content ids are checked by `check_modifiers`
    where a store is at hand."""
    if joker_id not in JOKER_CLASSES:
        raise KeyError(f"no implementation for joker {joker_id!r}")
    return JokerInstance(id=joker_id, edition=edition, stickers=tuple(stickers))


# --- binding and copying -------------------------------------------------------------------


def bind_jokers(
    instances: Sequence[JokerInstance],
    store: ContentStore,
    classes: Mapping[str, type[JokerBase]] | None = None,
) -> tuple[JokerBase, ...]:
    """One behavior object per owned joker, in slot order. Copiers take the behavior of the joker
    they copy (see `_bind_slot`). A copier with nothing to copy does nothing."""
    table = JOKER_CLASSES if classes is None else classes
    bound = []
    for slot in range(len(instances)):
        behavior = _bind_slot(slot, instances, store, table, ())
        behavior.slot = slot  # the joker's position keys its rolls (random_jokers.py)
        bound.append(behavior)
    return tuple(bound)


def _bind_slot(
    slot: int,
    instances: Sequence[JokerInstance],
    store: ContentStore,
    classes: Mapping[str, type[JokerBase]],
    chain: tuple[int, ...],
) -> JokerBase:
    inst = instances[slot]
    try:
        cls = classes[inst.id]
    except KeyError:
        raise KeyError(f"no implementation for joker {inst.id!r}") from None
    params = store.jokers[inst.id].params if inst.id in store.jokers else {}
    own = cls(inst, params)
    if cls.copies is None:
        return own
    target = _copy_target(slot, cls.copies, len(instances))
    if target is None or target in chain + (slot,):
        return own  # nothing to copy, or a loop (Blueprint and Brainstorm copy each other)
    source_inst = instances[target]
    if not store.jokers[source_inst.id].copyable or _debuffed(source_inst, store):
        return own  # uncopyable or debuffed sources are not copied
    source = _bind_slot(target, instances, store, classes, chain + (slot,))
    if source.copies is not None:
        return own  # the chain ended at a copier with nothing to copy
    # The copy takes the source's current state and the copier's own edition; no stickers.
    state = replace(
        source.instance,
        edition=inst.edition,
        stickers=(),
        perish_rounds=0,
    )
    return type(source)(state, source.params, is_copy=True)


def _copy_target(slot: int, rule: str, count: int) -> int | None:
    if rule == "right":
        return slot + 1 if slot + 1 < count else None
    if rule == "leftmost":
        return 0 if slot > 0 else None
    raise ValueError(f"unknown copy rule {rule!r}")


def _debuffed(joker: JokerInstance, store: ContentStore) -> bool:
    return PERISHABLE in joker.stickers and joker.perish_rounds >= store.stickers[PERISHABLE].rounds


# --- applying hooks and state changes ------------------------------------------------------


def joker_update(slot: int, joker: JokerBase, effect: Effect | None) -> Update | None:
    """The state change an Effect asks for, or None. A copy's own state never changes."""
    if effect is None or joker.is_copy:
        return None
    if effect.counter == 0 and effect.sell == 0 and not effect.reset:
        return None
    return (slot, effect.counter, effect.sell, effect.reset)


def apply_updates(
    instances: Sequence[JokerInstance], updates: Sequence[Update]
) -> tuple[JokerInstance, ...]:
    out = list(instances)
    for slot, counter, sell, reset in updates:
        current = out[slot]
        out[slot] = replace(
            current,
            counter=0 if reset else current.counter + counter,
            sell_bonus=current.sell_bonus + sell,
        )
    return tuple(out)


@dataclass(frozen=True, slots=True)
class FireResult:
    jokers: tuple[JokerInstance, ...]  # the owned jokers after the hook's changes (destroyed gone)
    money: int  # dollars the hooks paid
    entries: tuple[tuple[str, int], ...]  # (joker name, dollars) for the cash-out list
    # World changes for the engine to apply (it owns slots, consumables and the deck).
    created_jokers: tuple[str, ...] = ()  # joker ids to add, each only if a slot is free
    created_consumables: tuple[str, ...] = ()  # consumable ids, each only if a slot is free
    added_cards: tuple[Card, ...] = ()  # cards to add to the run's deck
    destroyed_cards: tuple[Card, ...] = ()  # cards to remove from the deck (Trading Card)
    upgraded_hands: tuple[HandType, ...] = ()  # hands to level up by one each (Burnt Joker)
    hands_added: int = 0  # added to the round's hands left (Burglar)
    discards_lost: bool = False  # the round's discards go to 0 (Burglar)
    added_to_hand: tuple[Card, ...] = ()  # cards to add to the hand and the deck (Certificate)
    # Sell dollars added to every owned joker (already applied to the jokers) and to every
    # consumable (Gift Card; the engine adds it to RunState.consumable_sell_bonus).
    sell_all: int = 0
    # Consumable ids to add with no room check (Perkeo's Negative copy).
    negative_consumables: tuple[str, ...] = ()
    extinct_ids: tuple[str, ...] = ()  # ids of jokers that went extinct (and were destroyed)


def fire(
    instances: Sequence[JokerInstance],
    store: ContentStore,
    hook: Callable[[JokerBase], Effect | None],
    choose: Callable[[Sequence[int]], int] | None = None,
) -> FireResult:
    """Run one hook over every live joker in slot order (debuffed ones are skipped).

    Money, world changes and state changes come back in the result. `choose` picks one slot out
    of a list of candidates for Madness-style random destruction; by default the hook's own
    `destroy_pick` (a seeded roll, see random_jokers.py) picks it.
    Destruction happens after every hook has run, so slots stay valid while hooks run, and
    Eternal jokers are never destroyed.
    """
    updates: list[Update] = []
    money = 0
    entries: list[tuple[str, int]] = []
    destroyed: set[int] = set()
    created: list[str] = []
    created_consumables: list[str] = []
    negative_consumables: list[str] = []
    added: list[Card] = []
    lost: list[Card] = []
    upgrades: list[HandType] = []
    to_hand: list[Card] = []
    hands_added = 0
    discards_lost = False
    sell_all = 0
    extinct_slots: list[int] = []
    random_sources: list[tuple[int, int]] = []  # (slot, pick roll) of each random destruction
    bound = bind_jokers(instances, store)
    for slot, joker in enumerate(bound):
        if joker.disabled or _debuffed(joker.instance, store):
            continue
        effect = hook(joker)
        if effect is None:
            continue
        money += effect.money
        if effect.money:
            label = screens.cash_out_text("joker", {"name": store.jokers[joker.id].name})
            entries.append((label, effect.money))
        update = joker_update(slot, joker, effect)
        if update is not None:
            updates.append(update)
        sell_all += effect.sell_all
        if effect.destroy_self:
            destroyed.add(slot)
            if effect.extinct:
                extinct_slots.append(slot)
        if effect.destroy_right and slot + 1 < len(instances):
            destroyed.add(slot + 1)
        if effect.destroy_random:
            random_sources.append((slot, effect.destroy_pick))
        created.extend(effect.create_jokers)
        created_consumables.extend(effect.create_consumables)
        negative_consumables.extend(effect.negative_consumables)
        added.extend(effect.add_cards)
        lost.extend(effect.destroy_cards)
        if effect.upgrade_hand is not None:
            upgrades.append(effect.upgrade_hand)
        to_hand.extend(effect.add_to_hand)
        hands_added += effect.hands_added
        discards_lost = discards_lost or effect.discards_lost
    if sell_all:
        updates.extend((slot, 0, sell_all, False) for slot in range(len(instances)))
    for source, pick_roll in random_sources:
        # Random destruction never picks the requesting joker itself, nor an Eternal one.
        pool = [
            slot
            for slot in range(len(instances))
            if slot not in destroyed and slot != source and not _is_eternal(instances[slot])
        ]
        if not pool:
            continue
        pick = choose(pool) if choose is not None else pool[pick_roll % len(pool)]
        destroyed.add(pick)
    # Eternal jokers are protected from every kind of destruction.
    destroyed = {slot for slot in destroyed if not _is_eternal(instances[slot])}
    extinct_ids = tuple(instances[s].id for s in extinct_slots if s in destroyed)
    new_jokers = apply_updates(instances, updates)
    survivors = tuple(joker for slot, joker in enumerate(new_jokers) if slot not in destroyed)
    return FireResult(
        survivors,
        money,
        tuple(entries),
        tuple(created),
        tuple(created_consumables),
        tuple(added),
        tuple(lost),
        tuple(upgrades),
        hands_added=hands_added,
        discards_lost=discards_lost,
        added_to_hand=tuple(to_hand),
        sell_all=sell_all,
        negative_consumables=tuple(negative_consumables),
        extinct_ids=extinct_ids,
    )


def _is_eternal(joker: JokerInstance) -> bool:
    return "eternal" in joker.stickers


def sell_half(price: int) -> int:
    """Half a price, rounded down, at least $1."""
    return max(1, price // 2)


def sell_values(instances: Sequence[JokerInstance], store: ContentStore) -> tuple[int, ...]:
    """Sell price of each owned joker before discounts: half its shop price (the cost plus the
    edition's cost, or Rental's $1), plus its sell bonus. shop.sell_values adds Liquidation's cut;
    the engine passes that one to the jokers' hooks. Local import: modifiers imports the state."""
    from balatro.modifiers import list_price

    return tuple(
        sell_half(list_price(store, joker.id, joker.edition, joker.stickers)) + joker.sell_bonus
        for joker in instances
    )


# --- stock jokers and copiers --------------------------------------------------------------


@register_joker
class PlainJoker(JokerBase):
    """Joker: +4 Mult."""

    id: ClassVar[str] = "joker"

    def on_independent(
        self,
        ctx: JokerContext,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> Effect | None:
        return Effect(mult=4)


@register_joker
class BlueprintJoker(JokerBase):
    """Blueprint: copies the joker to its right. The copying is done by bind_jokers."""

    id: ClassVar[str] = "blueprint"
    copies: ClassVar[str | None] = "right"


@register_joker
class BrainstormJoker(JokerBase):
    """Brainstorm: copies the leftmost joker. The copying is done by bind_jokers."""

    id: ClassVar[str] = "brainstorm"
    copies: ClassVar[str | None] = "leftmost"


def check_modifiers(
    joker_id: str, edition: str, stickers: tuple[str, ...], store: ContentStore
) -> None:
    """Raise ValueError unless this edition and sticker set is allowed on this joker."""
    if edition not in store.editions:
        raise ValueError(f"unknown edition {edition!r}")
    for sid in stickers:
        if sid not in store.stickers:
            raise ValueError(f"unknown sticker {sid!r}")
        if joker_id in store.stickers[sid].excluded:
            raise ValueError(f"{joker_id!r} cannot take the {sid} sticker")
    for a in stickers:
        for b in stickers:
            if a != b and b in store.stickers[a].conflicts:
                raise ValueError(f"stickers {a} and {b} cannot be on the same joker")
    if len(set(stickers)) != len(stickers):
        raise ValueError("a sticker is given twice")


# --- editions and stickers on jokers -------------------------------------------------------
# The rules for these live with the data: editions.yaml (Negative: no slot taken, +1 slot) and
# stickers.yaml (Perishable: debuffed after `rounds` rounds). The helpers below read them.

NEGATIVE = "negative"  # editions.yaml id; takes no joker slot and adds one
PERISHABLE = "perishable"  # stickers.yaml id
OwnedJoker = JokerInstance | JokerBase


def joker_slots_used(jokers: Sequence[OwnedJoker]) -> int:
    """Joker slots taken. A Negative joker takes none."""
    return sum(1 for joker in jokers if joker.edition != NEGATIVE)


def joker_slots_total(base_slots: int, jokers: Sequence[OwnedJoker]) -> int:
    """Joker slots available: the run's slots, plus one for each Negative joker held."""
    return base_slots + sum(1 for joker in jokers if joker.edition == NEGATIVE)


def is_debuffed(joker: OwnedJoker, store: ContentStore) -> bool:
    """A debuffed joker has no effect. Perishable debuffs once its copy has been around for the
    sticker's `rounds` rounds."""
    return PERISHABLE in joker.stickers and joker.perish_rounds >= store.stickers[PERISHABLE].rounds


def active_jokers(jokers: Sequence[JokerBase], store: ContentStore) -> tuple[JokerBase, ...]:
    """The jokers whose effects apply now: debuffed and disabled ones are left out, in order."""
    return tuple(j for j in jokers if not j.disabled and not is_debuffed(j, store))


# Joker classes live in their own modules; importing them here registers them. Kept at the end
# so those modules can import the base classes above.
from balatro.joker_classes import (  # noqa: E402,F401
    destruction_jokers,
    flat_jokers,
    hand_type_jokers,
    per_card_jokers,
    random_jokers,
    round_end_jokers,
    scaling_jokers,
    special_jokers,
)
