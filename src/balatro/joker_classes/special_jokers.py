"""Jokers from the mechanics pass C (balatrowiki.org; engine choices where the wiki is silent are
in docs/mechanism_questions.md). Each class is registered with @register_joker.

Engine hooks these use:
  - on_blind_select / on_round_end / on_discard / on_independent / on_card_destroyed (jokers.py)
  - on_shop_leave (jokers.py): the shop is left (Perkeo)
  - passive: Astronomer (free Planets and Celestial packs), Chicot (no Boss Blind effects)
  - after_sale (below): selling Diet Cola creates a Double Tag; selling Luchador disables the
    current Boss Blind. The engine calls it after every sale, since a sold joker has no hooks.

Boss disabling is a round flag (RoundState.boss_disabled). bosses.boss_id returns None while it
is set, so every boss rule turns off. `disable_boss` also undoes the boss's start-of-blind
changes (The Needle's hands, The Water's discards) and resets the score requirement.
"""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, ClassVar

from balatro import blinds
from balatro.cards import Card
from balatro.enums import BlindKind
from balatro.joker_classes.random_jokers import roll
from balatro.jokers import (
    RANDOM_TAROT,
    Effect,
    JokerBase,
    JokerContext,
    PassiveMods,
    is_debuffed,
    owned_passive,
    register_joker,
)

if TYPE_CHECKING:
    from balatro.content.registry import ContentStore
    from balatro.jokers import JokerInstance
    from balatro.state import RunState

YORICK_DISCARDS_PER_STEP = 23  # "every 23 cards discarded": each step is +X1 Mult
YORICK_X_PER_STEP = 1.0
CANIO_X_PER_FACE = 1.0  # "gains X1 Mult when a face card is destroyed"
BASEBALL_X_PER_UNCOMMON = 1.5  # "Uncommon Jokers each give X1.5 Mult"
DOUBLE_TAG = "double_tag"  # tags.yaml


def standard_boss_target(store: ContentStore, ante: int, stake: str, boss_id: str) -> int:
    """The score requirement of a Boss Blind with its boss effect off: the standard boss, 2x the
    ante's base chips. The Wall (4x) and Violet Vessel (6x) lose their multiplier. The Needle
    (1x) keeps its requirement (wiki: selling it does not change the score requirement)."""
    raw = blinds.target_chips(store, ante, BlindKind.BOSS, stake, boss_id)
    if boss_id == "the_needle":
        return raw
    mult = store.blinds[boss_id].chips_multiplier
    return round(raw / mult * 2.0)


def disable_boss(state: RunState, store: ContentStore) -> RunState:
    """Disable the current Boss Blind's effect for the rest of this blind (Luchador, Chicot).

    Reverts the boss's start-of-blind changes: The Needle's hands and The Water's discards go
    back to the round's base amounts. The score requirement becomes the standard boss one (the
    Wall and Violet Vessel lose their multiplier; The Needle's 1x is unchanged). The blind keeps
    its boss id, so the boss reward is still paid. Does nothing outside a boss blind or when the
    boss is already disabled.
    """
    r = state.round
    boss = None if r is None else r.blind.boss_id
    if r is None or boss is None or r.blind.kind is not BlindKind.BOSS or r.boss_disabled:
        return state
    passive = owned_passive(state.jokers, store)
    hands_left, discards_left = r.hands_left, r.discards_left
    if boss == "the_needle":
        hands_left += max(0, state.rules.hands_per_round + passive.hands - 1)
    if boss == "the_water":
        discards_left = state.rules.discards_per_round + passive.discards
    target = int(
        standard_boss_target(store, state.ante, state.stake, boss)
        * state.rules.blind_size_mult
    )
    new_round = replace(
        r,
        blind=replace(r.blind, target_chips=target),
        boss_disabled=True,
        hands_left=hands_left,
        discards_left=discards_left,
        disabled_joker=None,  # Crimson Heart's disabled joker belongs to the boss
    )
    return replace(state, round=new_round)


def after_sale(
    state: RunState,
    store: ContentStore,
    sold: JokerInstance,
    *,
    was_disabled_slot: bool,
    copied_id: str | None = None,
) -> RunState:
    """The effects of selling a joker that the joker's own hooks cannot carry.

    Diet Cola: sell it to create a free Double Tag (tags.gain_tag). Luchador: sell it to disable
    the current Boss Blind. A debuffed Luchador (Perishable) or one Crimson Heart disabled sells
    but does nothing. A Blueprint or Brainstorm that copies Diet Cola creates the tag too
    (`copied_id` is the id of the joker it copied). `state` is the state after the sale.
    """
    from balatro import tags

    if sold.id == "diet_cola" or copied_id == "diet_cola":
        return tags.gain_tag(state, store, DOUBLE_TAG)
    if sold.id == "luchador":
        if was_disabled_slot or is_debuffed(sold, store):
            return state
        return disable_boss(state, store)
    return state


@register_joker
class DietCola(JokerBase):
    """Diet Cola: sell this card to create a free Double Tag (see after_sale)."""

    id: ClassVar[str] = "diet_cola"


@register_joker
class Luchador(JokerBase):
    """Luchador: sell this card to disable the current Boss Blind (see after_sale). Selling it
    is legal during a boss blind as well as in the shop (engine._playing_actions)."""

    id: ClassVar[str] = "luchador"


@register_joker
class Chicot(JokerBase):
    """Chicot: disables the effect of every Boss Blind. The engine reads `bosses_disabled` when a
    round starts, so the target and the boss rules are set before the first hand."""

    id: ClassVar[str] = "chicot"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(bosses_disabled=True)


@register_joker
class Yorick(JokerBase):
    """Yorick: gains X1 Mult every 23 cards discarded, for the whole run. The counter holds the
    cards discarded so far; the Mult is 1 + X1 per whole 23."""

    id: ClassVar[str] = "yorick"

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        if not discarded:
            return None
        return Effect(counter=len(discarded))

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        steps = self.counter // YORICK_DISCARDS_PER_STEP
        if steps == 0:
            return None
        return Effect(x_mult=1 + YORICK_X_PER_STEP * steps)


@register_joker
class Canio(JokerBase):
    """Canio: gains X1 Mult each time a face card is destroyed. The engine calls
    on_card_destroyed for each destroyed card (engine._fire_destroyed). A debuffed face card
    (The Plant) does not count."""

    id: ClassVar[str] = "canio"

    def on_card_destroyed(self, ctx: JokerContext, card: Card) -> Effect | None:
        if card.debuffed or not ctx.is_face(card):
            return None
        return Effect(counter=1)

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if self.counter == 0:
            return None
        return Effect(x_mult=1 + CANIO_X_PER_FACE * self.counter)


@register_joker
class Cartomancer(JokerBase):
    """Cartomancer: create a random Tarot when a blind is selected (if there is room). The
    engine's apply_fire draws it only when a consumable slot is free."""

    id: ClassVar[str] = "cartomancer"

    def on_blind_select(self, ctx: JokerContext) -> Effect | None:
        return Effect(create_consumables=(RANDOM_TAROT,))


@register_joker
class Satellite(JokerBase):
    """Satellite: earn $1 at the end of each round per unique Planet card used this run.
    ctx.planets_used is the run's count (RunState.planets_used)."""

    id: ClassVar[str] = "satellite"
    PAYOUT: ClassVar[int] = 1  # "$1 ... per unique Planet card used this run"

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        money = self.PAYOUT * ctx.planets_used
        return Effect(money=money) if money else None


@register_joker
class Astronomer(JokerBase):
    """Astronomer: all Planet cards and Celestial Packs in the shop cost $0 (shop.offer_price).
    Not Planets in opened packs, and not other pack types."""

    id: ClassVar[str] = "astronomer"

    def passive(self, ctx: JokerContext) -> PassiveMods | None:
        return PassiveMods(astronomer=True)


@register_joker
class Perkeo(JokerBase):
    """Perkeo: at the end of the shop, creates a Negative copy of one random consumable held.
    The copy is added even with no free slot (Negative takes none). Consumables have no
    edition in the engine yet, so the copy is a plain consumable id."""

    id: ClassVar[str] = "perkeo"

    def on_shop_leave(self, ctx: JokerContext) -> Effect | None:
        if not ctx.consumables:
            return None
        pick = roll(self, ctx, "perkeo_copy", len(ctx.consumables))
        return Effect(negative_consumables=(ctx.consumables[pick],))


@register_joker
class BaseballCard(JokerBase):
    """Baseball Card: each Uncommon Joker held gives X1.5 Mult. Counts every owned Uncommon
    joker, debuffed ones included (wiki). It is Rare, so it does not count itself."""

    id: ClassVar[str] = "baseball_card"

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        uncommon = sum(1 for rarity in ctx.owned_rarities if rarity == "uncommon")
        if uncommon == 0:
            return None
        return Effect(x_mult=BASEBALL_X_PER_UNCOMMON**uncommon)
