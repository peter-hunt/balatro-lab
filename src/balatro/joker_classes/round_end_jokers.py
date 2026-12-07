"""Joker classes for roadmap M4 families 5 (discard and round end: money and sell value) and 6
(retriggers). Each class is registered with @register_joker.

Round-end money is paid in the cash-out (the jokers' stage, last). Discard hooks run once per
discard action (Mail-In Rebate counts per card). Retriggers return extra repeats of a scoring
or held card; the engine repeats the whole block (wiki, section 13). Seltzer's counter and
Rocket's counter are per-run state on the instance (see jokers.JokerInstance).

Not here: Business Card (its 1 in 2 chance waits for the chance helper in random_jokers.py),
To the Moon's interest (paid in economy.interest, which counts owned To the Moon jokers).
"""
from __future__ import annotations

from typing import ClassVar

from balatro.cards import Card
from balatro.enums import Rank, Suit
from balatro.hands import evaluate
from balatro.jokers import Effect, JokerBase, JokerContext, register_joker

HACK_RANKS = frozenset({Rank.TWO, Rank.THREE, Rank.FOUR, Rank.FIVE})


@register_joker
class FacelessJoker(JokerBase):
    """Faceless Joker: Earn $5 if 3 or more face cards are discarded at the same time."""

    id: ClassVar[str] = "faceless_joker"
    # "Earn $5 if 3 or more face cards are discarded at the same time"
    MIN_FACES: ClassVar[int] = 3
    PAYOUT: ClassVar[int] = 5

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        # Debuffed face cards do not count (wiki, Q30).
        faces = sum(1 for card in discarded if not card.debuffed and ctx.is_face(card))
        if faces < self.MIN_FACES:
            return None
        return Effect(money=self.PAYOUT)


@register_joker
class TradingCard(JokerBase):
    """Trading Card: If first discard of round has only 1 card, destroy it and earn $3."""

    id: ClassVar[str] = "trading_card"
    # "destroy it and earn $3"
    PAYOUT: ClassVar[int] = 3

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        # Only one card is discarded. A player's discard must be the round's first; The Hook's
        # forced discard does not use a discard, so it triggers every time it throws one card
        # (wiki: Trading_Card, "Blinds").
        if len(discarded) != 1 or (not ctx.forced_discard and ctx.discards_used != 1):
            return None
        return Effect(money=self.PAYOUT, destroy_cards=tuple(discarded))


@register_joker
class BurntJoker(JokerBase):
    """Burnt Joker: Upgrade the level of the first discarded poker hand each round."""

    id: ClassVar[str] = "burnt_joker"

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        # The first discard action of the round. Debuffed cards still count (wiki, Q30).
        if ctx.discards_used != 1 or not discarded:
            return None
        return Effect(upgrade_hand=evaluate(discarded).hand_type)


@register_joker
class MailInRebate(JokerBase):
    """Mail-In Rebate: Earn $5 for each discarded [rank], rank changes every round."""

    id: ClassVar[str] = "mail_in_rebate"
    # "Earn $5 for each discarded [rank]"
    PAYOUT: ClassVar[int] = 5

    def on_discard(self, ctx: JokerContext, discarded: list[Card]) -> Effect | None:
        # Per matching card (wiki, Q30). The round's rank is ctx.round_rank (set by the engine).
        if ctx.round_rank is None:
            return None
        matches = sum(
            1 for card in discarded if card.rank is ctx.round_rank and not card.is_stone()
        )
        if matches == 0:
            return None
        return Effect(money=self.PAYOUT * matches)


@register_joker
class ToDoList(JokerBase):
    """To Do List: Earn $4 if poker hand is a [Poker Hand], poker hand changes at end of round."""

    id: ClassVar[str] = "to_do_list"
    # "Earn $4 if poker hand is a [Poker Hand]"
    PAYOUT: ClassVar[int] = 4

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if ctx.round_hand is None or ctx.hand_type is not ctx.round_hand:
            return None
        return Effect(money=self.PAYOUT)


@register_joker
class Egg(JokerBase):
    """Egg: Gains $3 of sell value at end of round."""

    id: ClassVar[str] = "egg"
    # "Gains $3 of sell value at end of round"
    SELL_GAIN: ClassVar[int] = 3

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return Effect(sell=self.SELL_GAIN)


@register_joker
class GiftCard(JokerBase):
    """Gift Card: Add $1 of sell value to every Joker and Consumable card at end of round."""

    id: ClassVar[str] = "gift_card"
    # "Add $1 of sell value to every Joker and Consumable card at end of round". Jokers take it
    # through sell_all (their sell bonus); consumables take it through FireResult.sell_all into
    # RunState.consumable_sell_bonus (the engine's apply_fire).
    SELL_GAIN: ClassVar[int] = 1

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return Effect(sell_all=self.SELL_GAIN)


@register_joker
class GoldenJoker(JokerBase):
    """Golden Joker: Earn $4 at end of round."""

    id: ClassVar[str] = "golden_joker"
    # "Earn $4 at end of round"
    PAYOUT: ClassVar[int] = 4

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return Effect(money=self.PAYOUT)


@register_joker
class Rocket(JokerBase):
    """Rocket: Earn $1 at end of round. Payout increases by $2 when Boss Blind is defeated."""

    id: ClassVar[str] = "rocket"
    # "Earn $1 at end of round. Payout increases by $2 when Boss Blind is defeated"
    BASE_PAYOUT: ClassVar[int] = 1
    STEP: ClassVar[int] = 2  # per Boss Blind defeated; the counter counts defeats

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        return Effect(money=self.BASE_PAYOUT + self.STEP * self.counter)

    def on_boss_defeated(self, ctx: JokerContext) -> Effect | None:
        return Effect(counter=1)


@register_joker
class DelayedGratification(JokerBase):
    """Delayed Gratification: Earn $2 per discard if no discards are used by end of round."""

    id: ClassVar[str] = "delayed_gratification"
    # "Earn $2 per discard if no discards are used by end of round"
    PER_DISCARD: ClassVar[int] = 2

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        if ctx.discards_used:
            return None
        money = self.PER_DISCARD * ctx.discards_left
        return Effect(money=money) if money else None


@register_joker
class Cloud9(JokerBase):
    """Cloud 9: Earn $1 for each 9 in your full deck at end of round."""

    id: ClassVar[str] = "cloud_9"
    # "Earn $1 for each 9 in your full deck at end of round"
    PAYOUT: ClassVar[int] = 1

    def on_round_end(self, ctx: JokerContext) -> Effect | None:
        nines = sum(1 for card in ctx.full_deck if card.rank is Rank.NINE and not card.is_stone())
        money = self.PAYOUT * nines
        return Effect(money=money) if money else None


@register_joker
class ToTheMoon(JokerBase):
    """To the Moon: Earn an extra $1 of interest for every $5 you have at end of round.

    The interest itself is paid in economy.interest, which counts the owned To the Moon jokers
    that are not debuffed. This class has no hook.
    """

    id: ClassVar[str] = "to_the_moon"


@register_joker
class Matador(JokerBase):
    """Matador: Earn $8 if played hand triggers the Boss Blind ability."""

    id: ClassVar[str] = "matador"
    # "Earn $8 if played hand triggers the Boss Blind ability"
    PAYOUT: ClassVar[int] = 8

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        # The engine decides whether the played hand triggered the blind (bosses.matador_triggered).
        if not ctx.boss_triggered:
            return None
        return Effect(money=self.PAYOUT)


@register_joker
class GoldenTicket(JokerBase):
    """Golden Ticket: Played Gold cards earn $4 when scored."""

    id: ClassVar[str] = "golden_ticket"
    # "Played Gold cards earn $4 when scored"
    PAYOUT: ClassVar[int] = 4

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if card.enhancement != "gold":
            return None
        return Effect(money=self.PAYOUT)


@register_joker
class RoughGem(JokerBase):
    """Rough Gem: Played cards with Diamond suit earn $1 when scored."""

    id: ClassVar[str] = "rough_gem"
    # "Played cards with Diamond suit earn $1 when scored". Wild cards count as every suit.
    PAYOUT: ClassVar[int] = 1

    def on_card_scored(self, ctx: JokerContext, card: Card, played: list[Card]) -> Effect | None:
        if not card.counts_as_suit(Suit.DIAMONDS):
            return None
        return Effect(money=self.PAYOUT)


@register_joker
class Mime(JokerBase):
    """Mime: Retrigger all card held in hand abilities."""

    id: ClassVar[str] = "mime"
    RETRIGGERS: ClassVar[int] = 1

    def held_retriggers(self, ctx: JokerContext, card: Card) -> int:
        return self.RETRIGGERS


@register_joker
class Dusk(JokerBase):
    """Dusk: Retrigger all played cards in final hand of the round."""

    id: ClassVar[str] = "dusk"
    RETRIGGERS: ClassVar[int] = 1

    def retriggers(
        self,
        ctx: JokerContext,
        card: Card,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> int:
        return self.RETRIGGERS if ctx.is_final_hand else 0


@register_joker
class Seltzer(JokerBase):
    """Seltzer: Retrigger all cards played for the next 10 hands.

    The counter counts hands played. The retrigger reads the counter as it stood before the hand,
    so the 10th hand is retriggered. The joker is destroyed right after that hand is resolved
    (wiki: "disappear after the 10th hand is played and retriggered"), through on_hand_resolved.
    """

    id: ClassVar[str] = "seltzer"
    # "Retrigger all cards played for the next 10 hands"
    HANDS: ClassVar[int] = 10

    def on_hand_played(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        return Effect(counter=1)

    def retriggers(
        self,
        ctx: JokerContext,
        card: Card,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> int:
        return 1 if self.counter < self.HANDS else 0

    def on_hand_resolved(self, ctx: JokerContext, played: list[Card]) -> Effect | None:
        # After the 10th hand (its counter is now 10). A copy never removes its copier.
        if self.is_copy or self.counter < self.HANDS:
            return None
        return Effect(destroy_self=True)


@register_joker
class SockAndBuskin(JokerBase):
    """Sock and Buskin: Retrigger all played face cards."""

    id: ClassVar[str] = "sock_and_buskin"
    RETRIGGERS: ClassVar[int] = 1

    def retriggers(
        self,
        ctx: JokerContext,
        card: Card,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> int:
        return self.RETRIGGERS if ctx.is_face(card) else 0


@register_joker
class HangingChad(JokerBase):
    """Hanging Chad: Retrigger first played card used in scoring 2 additional times."""

    id: ClassVar[str] = "hanging_chad"
    RETRIGGERS: ClassVar[int] = 2

    def retriggers(
        self,
        ctx: JokerContext,
        card: Card,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> int:
        if not scoring_cards or card is not scoring_cards[0]:
            return 0
        return self.RETRIGGERS


@register_joker
class Hack(JokerBase):
    """Hack: Retrigger each played 2, 3, 4, or 5."""

    id: ClassVar[str] = "hack"
    RETRIGGERS: ClassVar[int] = 1

    def retriggers(
        self,
        ctx: JokerContext,
        card: Card,
        played: list[Card],
        scoring_cards: list[Card],
    ) -> int:
        if card.is_stone() or card.rank not in HACK_RANKS:
            return 0
        return self.RETRIGGERS


@register_joker
class Acrobat(JokerBase):
    """Acrobat: X3 Mult on final hand of round."""

    id: ClassVar[str] = "acrobat"
    # "X3 Mult on final hand of round"
    X_MULT: ClassVar[float] = 3.0

    def on_independent(
        self, ctx: JokerContext, played: list[Card], scoring_cards: list[Card]
    ) -> Effect | None:
        if not ctx.is_final_hand:
            return None
        return Effect(x_mult=self.X_MULT)
