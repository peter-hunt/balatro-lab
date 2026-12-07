"""Run state. Immutable; every engine step returns a new RunState."""
from __future__ import annotations

from dataclasses import dataclass, field

from balatro.blinds import BlindInfo
from balatro.cards import Card, Deck
from balatro.content.schema import RulesDef
from balatro.enums import BlindKind, HandType, Phase, Rank, Suit
from balatro.jokers import JokerInstance
from balatro.rng import RngState
from balatro.scoring import HandLevel


@dataclass(frozen=True, slots=True)
class RunRules:
    """Starting values. Loaded from data/rules.toml, overridable for tests and experiments."""

    hand_size: int = 8
    hands_per_round: int = 4
    discards_per_round: int = 3
    joker_slots: int = 5
    consumable_slots: int = 2
    starting_money: int = 4
    max_ante: int = 8
    # Deck modifiers (balatro/decks.py). Defaults are the base game.
    balance_chips_mult: bool = False  # Plasma: average chips and mult before the final product
    blind_size_mult: float = 1.0  # Plasma: every blind's target is multiplied by this
    hand_end_money: int = 1  # $ per unused hand when a round is won (base game; Green pays 2)
    discard_end_money: int = 0  # $ per unused discard when a round is won (Green pays 1)
    earns_interest: bool = True  # Green Deck earns no interest

    @staticmethod
    def from_content(rules: RulesDef) -> RunRules:
        return RunRules(
            hand_size=rules.hand_size,
            hands_per_round=rules.hands_per_round,
            discards_per_round=rules.discards_per_round,
            joker_slots=rules.joker_slots,
            consumable_slots=rules.consumable_slots,
            starting_money=rules.starting_money,
            max_ante=rules.max_ante,
        )


@dataclass(frozen=True, slots=True)
class RoundState:
    blind: BlindInfo
    deck: Deck
    hand: tuple[Card, ...]
    discard_pile: tuple[Card, ...]
    hands_left: int
    discards_left: int
    chips_scored: int
    hand_size: int  # rules.hand_size plus Juggle Tags taken before this round
    # Hand types played in this blind (Eye, Mouth read it).
    hand_types: tuple[HandType, ...] = ()
    # Index into RunState.jokers of the joker Crimson Heart disables for the next hand.
    disabled_joker: int | None = None
    # Discard actions taken this round (Trading Card, Burnt Joker, Delayed Gratification).
    discards_used: int = 0
    # Round-chosen values for Mail-In Rebate and To Do List. Set by the engine only when the
    # owning joker is held, so runs without them draw nothing extra.
    round_rank: Rank | None = None
    round_hand: HandType | None = None
    # Castle's suit this round (weighted by the deck at round start; None without Castle).
    round_suit: Suit | None = None
    # The boss's effect is off for this blind (Luchador sold, Chicot). bosses.boss_id reads None
    # while it is set; the boss's reward is still paid (special_jokers.disable_boss).
    boss_disabled: bool = False
    # Verdant Leaf: True once a Joker has been sold in this blind, which lifts the debuff.
    verdant_cleared: bool = False
    # Cards added at blind select (Marble Joker's Stone card): Verdant Leaf does not debuff them
    # (wiki, Verdant Leaf). Compared by identity.
    verdant_exempt: tuple[Card, ...] = ()
    # Cerulean Bell: the card that must be in every play and discard (plain, as in the deck).
    # The engine picks a new one when it is no longer in hand (bosses.ensure_forced).
    forced_card: Card | None = None


@dataclass(frozen=True, slots=True)
class PackChoice:
    kind: str  # "tarot" | "planet" | "spectral" | "joker" | "playing_card"
    item_id: str  # content id
    target_pool: str  # "none" | "hand" | "jokers" | "consumables"
    target_count: int = 0
    # False when the engine cannot apply this item yet (effect or card generation not written).
    # Checked when the pack is rolled, so legal_actions needs no content store.
    implemented: bool = True
    edition: str = "base"  # jokers only
    stickers: tuple[str, ...] = ()  # jokers only
    card: Card | None = None  # playing_card only: the card that joins the deck when taken


@dataclass(frozen=True, slots=True)
class PackState:
    """An open booster pack. While set on RunState, only pack actions are legal."""

    pack_id: str
    choices: tuple[PackChoice, ...]
    picks_remaining: int  # mega packs allow more than one pick
    return_phase: Phase  # usually SHOP
    # Arcana and Spectral packs: hand-size cards drawn at random from the run's deck when the pack
    # opens. Tarots and spectrals that act on cards act on these, by position (packs.hand_view).
    hand: tuple[Card, ...] = ()


@dataclass(frozen=True, slots=True)
class Offer:
    kind: str  # "joker", "pack", "voucher", "tarot", "planet" or "spectral"
    item_id: str
    price: int  # list price before discounts (see shop.offer_price)
    # False for a joker whose code is not written yet. It is shown, but cannot be bought.
    implemented: bool = True
    edition: str = "base"  # jokers only: the edition it is sold with
    stickers: tuple[str, ...] = ()  # jokers only: the stickers it is sold with
    # True when a shop tag makes it free (tags.enter_shop). Price is then $0 (shop.offer_price).
    free: bool = False
    # Playing cards only (Magic Trick): the card that joins the run's deck when bought.
    card: Card | None = None


@dataclass(frozen=True, slots=True)
class ShopState:
    """Offers in fixed slots. Random card slots come first, then packs, then vouchers.

    A bought or sold-out slot is None, so slot numbers stay the same until the next reroll or
    shop. `random_slots` says how many leading slots a reroll replaces.
    """

    offers: tuple[Offer | None, ...]
    reroll_cost: int
    random_slots: int = 0


@dataclass(frozen=True, slots=True)
class RunState:
    rules: RunRules
    phase: Phase
    ante: int
    money: int
    rng: RngState
    # The run's deck, fixed when the run starts (deck effects such as Erratic change it here).
    # Each round shuffles these cards, so the rounds of a run use the same cards.
    deck_id: str | None = None  # id in data/decks.yaml; None means the base rules and deck
    # id in data/stakes.yaml. Stake effects (such as Eternal stickers in the shop) follow it.
    stake: str = "white"
    deck_cards: tuple[Card, ...] = field(default_factory=lambda: Deck.standard().cards)
    # Gros Michel has destroyed itself this run: it leaves the pool and Cavendish enters it.
    gros_michel_extinct: bool = False
    deck_start_size: int = 52  # the deck's card count at the start of the run (Erosion)
    hand_levels: dict[HandType, HandLevel] = field(default_factory=dict)
    # Hand types played (evaluated top type, not discards) at least once this run.
    # Gates planets with requires_played. Kept for the whole run, across blinds and antes.
    played_hands: frozenset[HandType] = frozenset()
    jokers: tuple[JokerInstance, ...] = ()
    consumables: tuple[str, ...] = ()  # content ids, in slot order
    # Extra sell dollars of each consumable, in slot order (Gift Card adds $1 each round). Shorter
    # than `consumables`: a missing entry is 0. Use consumable_bonuses() to read it padded, and
    # move or drop entries together with `consumables` (sell, use, move).
    consumable_sell_bonus: tuple[int, ...] = ()
    # Which consumables are Negative (Perkeo's copies), in slot order; missing entries are False.
    # A Negative consumable adds one slot while held (wiki, Negative). Use consumable_negatives().
    consumable_negative: tuple[bool, ...] = ()
    # Owned voucher ids (base or upgraded). A voucher's permanent rule changes are applied to
    # `rules` when bought; ongoing effects are read from this set.
    vouchers: frozenset[str] = frozenset()
    # The blind the next PLAYING phase starts with. Advanced when a round is won.
    next_blind: BlindKind = BlindKind.SMALL
    round: RoundState | None = None  # None outside PLAYING, except after a win or loss
    shop: ShopState | None = None  # set while phase is SHOP
    # Shops entered in this run, counting the current one. The first shop always has a Buffoon
    # pack in its first pack slot.
    shops_visited: int = 0
    pack: PackState | None = None  # set while a booster pack is open (overlays SHOP)
    # Boss of the current ante, chosen when the ante starts (blinds.assign_boss). Named before
    # the boss is played, so the boss blind can be shown and rerolled.
    ante_boss: str | None = None  # id in blinds.yaml
    # Appearances of each boss id in this run (defeated or rerolled). Drives the draw.
    boss_counts: dict[str, int] = field(default_factory=dict)
    boss_rerolls_used: int = 0  # paid (voucher) rerolls this ante
    # Hand types played this run, with counts (The Ox reads the most played one).
    hand_play_counts: dict[HandType, int] = field(default_factory=dict)
    # The hand The Ox is fixed to for this ante (None when the ante's boss is not The Ox).
    ox_hand: HandType | None = None
    # Cards played earlier in this ante (The Pillar debuffs them). Reset when the ante starts.
    ante_played: tuple[Card, ...] = ()
    # The last Tarot or Planet used this run, for The Fool. Never The Fool itself.
    last_tarot_or_planet: str | None = None
    # Unique Planet cards used this run (Satellite pays $1 each at the end of a round).
    planets_used: frozenset[str] = frozenset()
    # Ectoplasm uses this run. Each use lowers hand size by one more than the last (wiki).
    ectoplasm_uses: int = 0
    # Counters that skip tags and money tags read.
    skipped_blinds: int = 0  # Small and Big Blinds skipped this run (Speed Tag)
    hands_played: int = 0  # hands played this run (Handy Tag)
    unused_discards: int = 0  # discards left unused at round wins this run (Garbage Tag)
    # Tags held, oldest first. Tags whose effect is not applied yet stay here.
    tags: tuple[str, ...] = ()  # ids in tags.yaml
    # Blinds entered this run, counted from 1. Goes up each time a blind is selected to play.
    round_number: int = 0
    # Unlock tracking (unlocks.py). `stats` counts this run; the profile fields are what the
    # profile held when the run began (empty on a fresh profile).
    stats: dict[str, int] = field(default_factory=dict)
    profile_totals: dict[str, int] = field(default_factory=dict)
    profile_unlocked: frozenset[str] = frozenset()
    # The round-chosen picks of To Do List (a poker hand), Mail-In Rebate (a rank) and Castle (a
    # suit). The game changes them at the end of a round, so the shop already shows the new pick;
    # RoundState copies them when a blind starts (run_setup.refresh_round_choices).
    todo_hand: HandType | None = None
    mail_rank: Rank | None = None
    castle_suit: Suit | None = None


def consumable_bonuses(state: RunState) -> tuple[int, ...]:
    """Sell bonus of every consumable in slot order, padded with 0 (consumable_sell_bonus)."""
    bonus = state.consumable_sell_bonus
    return tuple(bonus[i] if i < len(bonus) else 0 for i in range(len(state.consumables)))


def consumable_negatives(state: RunState) -> tuple[bool, ...]:
    """Negative flag of every consumable in slot order, padded with False."""
    flags = state.consumable_negative
    return tuple(flags[i] if i < len(flags) else False for i in range(len(state.consumables)))


def consumable_capacity(state: RunState) -> int:
    """Consumable slots: the rules' count plus one for each held Negative consumable."""
    return state.rules.consumable_slots + sum(consumable_negatives(state))


def require_round(state: RunState) -> RoundState:
    """The blind in progress. Raises when no blind is in progress (a bug in the caller)."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    return state.round
