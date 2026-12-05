"""Scoring for one played hand: a running tally, updated in order.

Order follows the wiki's activation sequence (Guide: Activation Sequence, checked 2026-12-03).
The tests lock this in:
  1. Start from the hand's level: base chips and base mult.
  2. On-played jokers, in slot order, before any card scores (on_hand_played).
  3. Scoring cards, left to right in played order. For each card, repeated once per retrigger
       (Red Seal, joker retriggers such as Hanging Chad; retriggers add):
       its base chips, its scored enhancement, its Gold seal money, its edition,
       then each joker's on_card_scored hook for that card, in slot order.
       Debuffed cards are skipped entirely.
  4. Held-in-hand cards, in hand order. For each card:
       its held enhancement (Steel), then each joker's on_card_held hook, in slot order.
  5. Independent jokers, in slot order, after the held cards (on_independent).
  6. Consumable effects, Observatory (not implemented yet).
  7. Plasma balance, if the run's deck has it: chips and mult both become their average.
  8. total = floor(chips * mult)

Plasma balancing (stage 7, the Plasma Deck) averages chips and mult before the product.
A debuffed joker (Perishable, past its rounds) is skipped entirely, like a debuffed card.
A joker's own edition (Foil, Holographic, Polychrome) applies in stage 5, right after that
joker's own effect. Negative has no scoring effect.
Not implemented yet: boss blind effects (wiki stage 1), Observatory's planet multiplier (stage 6).

An Effect applies as: chips += effect.chips, mult = (mult + effect.mult) * effect.x_mult.
The tally is running, so order changes the result when multiplicative effects are involved.

Enhancements apply only at their own trigger: Bonus, Mult, Stone and Glass when scored,
Steel when held, Gold at round end (not in this stage). Wild has no numeric effect.
Lucky (scored) rolls two independent chances per activation: +20 Mult (1 in 5) and $20 (1 in 15).
Vampire's stripping happens before stage 3 (see the stage 2 comment in score_hand). Glass cards
that break are reported in ScoreBreakdown.glass_breaks; the engine destroys them after the hand.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from balatro.cards import Card
from balatro.content.registry import ContentStore
from balatro.enums import HandType
from balatro.hands import HandResult
from balatro.jokers import (
    Effect,
    JokerBase,
    JokerContext,
    Update,
    is_debuffed,
    joker_update,
)
from balatro.rng import keyed_value


@dataclass(frozen=True, slots=True)
class HandLevel:
    level: int
    chips: int
    mult: int


@dataclass(frozen=True, slots=True)
class Tally:
    chips: float
    mult: float

    def apply(self, effect: Effect) -> Tally:
        return Tally(
            chips=self.chips + effect.chips,
            mult=(self.mult + effect.mult) * effect.x_mult,
        )


@dataclass(frozen=True, slots=True)
class ScoreStep:
    source: str  # "hand", "card:<i>", "enhancement:<id>", "edition:<id>", "joker:<id>", "held:..."
    chips: float  # running totals after this step
    mult: float
    effect: Effect | None = None  # what this step added; None for the hand's base and Plasma
    copied: bool = False  # a joker activation from a copier (Blueprint, Brainstorm)


@dataclass(frozen=True, slots=True)
class ScoreBreakdown:
    hand_type: HandType
    steps: tuple[ScoreStep, ...]
    chips: float
    mult: float
    total: int
    money: int = 0  # dollars earned while scoring (Gold seal, joker money); paid at once
    # Joker state changes asked for by this hand's hooks; the engine applies them (jokers.py).
    joker_updates: tuple[Update, ...] = ()
    # World changes from this hand's hooks, applied by the engine: consumables to create (each
    # only if a slot is free), cards to add to the deck, and permanent card edits as
    # (played index, edited card) pairs (Hiker's bonus, Midas Mask's Gold).
    created_consumables: tuple[str, ...] = ()
    added_cards: tuple[Card, ...] = ()
    card_changes: tuple[tuple[int, Card], ...] = ()
    # Played indices of Glass cards that broke after this hand (1 in 4 each, once per card). The
    # engine destroys them, unless the hand is a void play.
    glass_breaks: tuple[int, ...] = ()


# Lucky: 1 in 5 for +20 Mult, and 1 in 15 for $20, each rolled separately (wiki: Lucky Card).
LUCKY_MULT_ODDS = 5
LUCKY_MULT = 20
LUCKY_MONEY_ODDS = 15
LUCKY_MONEY = 20
GLASS_BREAK_ODDS = 4  # Glass: 1 in 4 chance to break after the hand (wiki: Glass Card)


def _card_chance(ctx: JokerContext, key: str, n: int) -> bool:
    """A "1 in n" chance for a card-level roll (Lucky, Glass), read from the group's seed
    (joker_chance.py draws the seed; Oops! All 6s doubles it, as for jokers). Keys start with
    "enh|" so they never collide with a joker's keys, which start with its slot number."""
    winners = 2 if ctx.odds_doubled else 1
    return keyed_value(ctx.roll_seed, key) % n < winners


def _lucky(
    tally: Tally, steps: list[ScoreStep], ctx: JokerContext, label: str
) -> tuple[Tally, int, bool]:
    """One Lucky card activation: its two independent chances. Returns (tally, money, any hit).
    The keys carry the card's roll tag, so each repeat of the card rolls again."""
    mult_hit = _card_chance(ctx, f"enh|lucky|mult|{ctx.roll_tag}", LUCKY_MULT_ODDS)
    money_hit = _card_chance(ctx, f"enh|lucky|money|{ctx.roll_tag}", LUCKY_MONEY_ODDS)
    if mult_hit:
        tally = _apply(tally, Effect(mult=LUCKY_MULT), steps, f"{label}:lucky:mult")
    if money_hit:
        tally = _apply(tally, Effect(money=LUCKY_MONEY), steps, f"{label}:lucky:money")
    return tally, LUCKY_MONEY if money_hit else 0, mult_hit or money_hit


def score_hand(
    played: Sequence[Card],
    hand: HandResult,
    levels: dict[HandType, HandLevel],
    jokers: Sequence[JokerBase],
    ctx: JokerContext,
    store: ContentStore,
    held: Sequence[Card] = (),
    balance_chips_mult: bool = False,
    consumable_x_mult: float = 1.0,
) -> ScoreBreakdown:
    """Score one played hand. `played` is in played (hand) order. `held` is the hand left over.
    `consumable_x_mult` is the X mult from held consumables (Observatory's planets), stage 6.
    `jokers` are bound behavior objects in slot order (jokers.bind_jokers); debuffed and disabled
    ones are skipped, but slot numbers still count them."""
    level = levels[hand.hand_type]
    tally = Tally(chips=level.chips, mult=level.mult)
    steps = [ScoreStep("hand", tally.chips, tally.mult)]
    money = 0
    updates: list[Update] = []

    live = [
        (slot, joker)
        for slot, joker in enumerate(jokers)
        if not joker.disabled and not is_debuffed(joker, store)
    ]
    played_list = list(played)
    scoring_cards = [played_list[i] for i in hand.scoring_indices]
    created_consumables: list[str] = []
    added_cards: list[Card] = []
    edited: dict[int, Card] = {}  # played index -> the card after its permanent edits

    def joker_effect(slot: int, joker: JokerBase, effect: Effect | None, source: str) -> None:
        nonlocal tally, money
        if effect is None:
            return
        tally = _apply(tally, effect, steps, source, copied=joker.is_copy)
        money += effect.money
        update = joker_update(slot, joker, effect)
        if update is not None:
            updates.append(update)
        created_consumables.extend(effect.create_consumables)
        added_cards.extend(effect.add_cards)

    # 2. On-played jokers, before any card scores. Vampire strips the scoring cards' enhancements
    #    here, so a stripped card does not score its enhancement this hand (wiki: Vampire).
    strip = False
    for slot, joker in live:
        effect = joker.on_hand_played(ctx, played_list, scoring_cards)
        strip = strip or (effect is not None and effect.strip_enhancements)
        joker_effect(slot, joker, effect, f"joker:{joker.id}")
    stripped: dict[int, Card] = {}
    if strip:
        for i in hand.scoring_indices:
            card = played_list[i]
            if card.enhancement is not None and not card.debuffed:
                stripped[i] = replace(card, enhancement=None)
                edited[i] = stripped[i]

    # 3. Scoring cards, with per-card joker effects interleaved. Each card repeats once per
    #    retrigger; a repeat runs the whole per-card block again.
    for i in hand.scoring_indices:
        card = stripped.get(i, played_list[i])
        if played_list[i].debuffed:
            continue
        repeats = 1 + _retrigger_count(
            ctx, card, played_list, scoring_cards, [j for _, j in live], store
        )
        for r in range(repeats):
            label = f"card:{i}" if r == 0 else f"retrigger{r}:card:{i}"
            if r > 0:  # a marker: this card's effects run again
                steps.append(ScoreStep(f"{label}:repeat", tally.chips, tally.mult, Effect()))
            # Each repeat of a card rolls its own chances (joker_chance.py): the roll tag names
            # the card's position and the repeat.
            card_ctx = replace(ctx, roll_tag=f"p{i}r{r}")
            tally = _apply(tally, Effect(chips=card.chips()), steps, label)
            tally = _apply_enhancement(tally, card, "scored", steps, store, label)
            if card.enhancement == "lucky":
                tally, lucky_money, lucky_hit = _lucky(tally, steps, card_ctx, label)
                money += lucky_money
                if lucky_hit:
                    for slot, joker in live:
                        update = joker_update(slot, joker, joker.on_lucky_trigger(card_ctx, card))
                        if update is not None:
                            updates.append(update)
            if card.seal is not None and store.seals[card.seal].trigger == "played_scored":
                seal_money = store.seals[card.seal].money
                money += seal_money
                _apply(tally, Effect(money=seal_money), steps, f"{label}:seal:{card.seal}")
            if card.edition is not None:
                tally = _apply(
                    tally,
                    _edition_effect(card.edition, store),
                    steps,
                    f"{label}:edition:{card.edition}",
                )
            for slot, joker in live:
                effect = joker.on_card_scored(card_ctx, card, played_list)
                joker_effect(slot, joker, effect, f"joker:{joker.id}:{label}")
                if effect is not None and (effect.card_bonus or effect.card_enhancement):
                    edited[i] = _edit_card(edited.get(i, played_list[i]), effect)

    # Glass cards break after all scoring, once per card (retriggers do not roll again). The
    # check reads the card after its edits, so a card stripped or converted this hand is safe.
    glass_breaks = tuple(
        i
        for i in hand.scoring_indices
        if not played_list[i].debuffed
        and edited.get(i, played_list[i]).enhancement == "glass"
        and _card_chance(ctx, f"enh|glass|break|p{i}", GLASS_BREAK_ODDS)
    )

    # 4. Held-in-hand cards, in hand order. Each repeats once per held retrigger (Mime).
    for j, card in enumerate(held):
        if card.debuffed:
            continue
        repeats = 1 + sum(joker.held_retriggers(ctx, card) for _, joker in live)
        for r in range(repeats):
            label = f"held:{j}" if r == 0 else f"retrigger{r}:held:{j}"
            if r > 0:
                steps.append(ScoreStep(f"{label}:repeat", tally.chips, tally.mult, Effect()))
            tally = _apply_enhancement(tally, card, "held", steps, store, label)
            held_ctx = replace(ctx, roll_tag=f"h{j}r{r}")
            for slot, joker in live:
                effect = joker.on_card_held(held_ctx, card)
                joker_effect(slot, joker, effect, f"joker:{joker.id}:{label}")

    # 5. Independent jokers, after the held cards. A joker's own edition follows its effect.
    for slot, joker in live:
        effect = joker.on_independent(ctx, played_list, scoring_cards)
        joker_effect(slot, joker, effect, f"joker:{joker.id}")
        edition = _joker_edition_effect(joker, store)
        if edition is not None:
            tally = _apply(tally, edition, steps, f"joker:{joker.id}:edition:{joker.edition}")

    # 6. Consumable effects: Observatory's X1.5 per planet card held for this hand.
    if consumable_x_mult != 1.0:
        tally = Tally(chips=tally.chips, mult=tally.mult * consumable_x_mult)
        steps.append(
            ScoreStep(
                "consumable:observatory",
                tally.chips,
                tally.mult,
                Effect(x_mult=consumable_x_mult),
            )
        )

    # 7. Plasma: chips and mult both become their average.
    if balance_chips_mult:
        average = (tally.chips + tally.mult) / 2
        tally = Tally(chips=average, mult=average)
        steps.append(ScoreStep("deck:plasma_balance", average, average))

    total = math.floor(tally.chips * tally.mult)
    return ScoreBreakdown(
        hand_type=hand.hand_type,
        steps=tuple(steps),
        chips=tally.chips,
        mult=tally.mult,
        total=total,
        money=money,
        joker_updates=tuple(updates),
        created_consumables=tuple(created_consumables),
        added_cards=tuple(added_cards),
        card_changes=tuple(sorted(edited.items())),
        glass_breaks=glass_breaks,
    )


def _edit_card(card: Card, effect: Effect) -> Card:
    """The card after a joker's permanent edit: Hiker's bonus chips, Midas Mask's enhancement."""
    return replace(
        card,
        bonus_chips=card.bonus_chips + effect.card_bonus,
        enhancement=effect.card_enhancement or card.enhancement,
    )


def _retrigger_count(
    ctx: JokerContext,
    card: Card,
    played: list[Card],
    scoring_cards: list[Card],
    jokers: Sequence[JokerBase],
    store: ContentStore,
) -> int:
    """Extra repeats for one scoring card: its seal (Red Seal) plus every joker's retriggers."""
    extra = 0
    if card.seal is not None and store.seals[card.seal].trigger == "retrigger":
        extra += store.seals[card.seal].retriggers
    for joker in jokers:
        extra += joker.retriggers(ctx, card, played, scoring_cards)
    return extra


def _apply(
    tally: Tally, effect: Effect, steps: list[ScoreStep], source: str, copied: bool = False
) -> Tally:
    tally = tally.apply(effect)
    steps.append(ScoreStep(source, tally.chips, tally.mult, effect, copied))
    return tally


def _apply_enhancement(
    tally: Tally,
    card: Card,
    trigger: str,
    steps: list[ScoreStep],
    store: ContentStore,
    label: str,
) -> Tally:
    """Apply the card's enhancement only if its trigger matches this stage. `label` names the card
    activation it belongs to (for example "card:0" or "retrigger1:held:2")."""
    if card.enhancement is None:
        return tally
    enh = store.enhancements[card.enhancement]
    if enh.trigger != trigger:
        return tally
    effect = Effect(chips=enh.chips, mult=enh.mult, x_mult=enh.x_mult)
    return _apply(tally, effect, steps, f"{label}:enhancement:{card.enhancement}")


def _edition_effect(edition_id: str, store: ContentStore) -> Effect:
    d = store.editions[edition_id]
    return Effect(chips=d.chips, mult=d.mult, x_mult=d.x_mult)


def _joker_edition_effect(joker: JokerBase, store: ContentStore) -> Effect | None:
    """A joker's own edition bonus, or None when the edition has no numeric effect."""
    d = store.editions[joker.edition]
    if d.chips == 0 and d.mult == 0 and d.x_mult == 1.0:
        return None
    return _edition_effect(joker.edition, store)
