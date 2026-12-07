"""Typed content records, one per YAML file. Plain frozen dataclasses.

Each record's `id` is its YAML mapping key, so YAML entries never repeat it.
Field names must match the YAML keys exactly; unknown or missing keys are load errors.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class RulesDef:
    hand_size: int
    hands_per_round: int
    discards_per_round: int
    joker_slots: int
    consumable_slots: int
    starting_money: int
    max_ante: int
    ante_base_chips: tuple[int, ...]  # index 0 = ante 1
    hand_hierarchy: tuple[str, ...]  # hand ids, highest first


@dataclass(frozen=True, slots=True)
class HandDef:
    id: str
    name: str
    base_chips: int
    base_mult: int
    level_chips: int
    level_mult: int
    # Secret hands are hidden in the hands page until played once in the run.
    secret: bool = False


@dataclass(frozen=True, slots=True)
class PlanetDef:
    id: str
    name: str
    hand: str  # id in hands.yaml
    effect: str = "planet.level_up"
    # Hand id that must have been played in this run before this planet can appear in shops
    # or celestial packs. None means always available. Only played hands count (not discards),
    # and only the evaluated top hand type counts (a Flush Five does not unlock Flush House).
    requires_played: str | None = None


@dataclass(frozen=True, slots=True)
class TarotDef:
    id: str
    name: str
    effect: str  # key into the effect registry
    targets: int = 0  # how many hand cards it acts on (the maximum when up_to)
    up_to: bool = False  # "up to N": 1..targets cards may be selected
    text: str = ""  # what it does, shown by the CLI


@dataclass(frozen=True, slots=True)
class JokerDef:
    id: str
    name: str
    cost: int | None  # None for legendary jokers (not shop items)
    rarity: str  # common | uncommon | rare | legendary
    unlock: str  # "start" or the requirement text
    effect_type: str  # mult | chips | chips_mult | xmult | money | retrigger | misc
    trigger: str  # independent | on_scored | on_held | on_discard | on_played | ...
    text: str  # effect text as given in the source list
    impl: str | None = None  # class id in balatro.jokers, once implemented
    status: str = "planned"  # planned | implemented
    copyable: bool = True  # False: Blueprint and Brainstorm cannot copy this joker
    # Numbers a joker's code reads (for example chips per card). Empty for most jokers.
    params: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BlindDef:
    id: str
    name: str
    kind: str  # "small" | "big" | "boss"
    chips_multiplier: float  # times the ante's base chips (antes.yaml)
    description: str
    min_ante: int | None  # first ante it can appear in; None means any
    reward: int  # money for beating it
    matador_compatible: bool
    showdown: bool  # Showdown Boss, only at antes 8/16/24/32
    effect: str | None = None


@dataclass(frozen=True, slots=True)
class DeckDef:
    id: str
    name: str
    text: str  # effect text as given in the source list
    unlock: str  # "start" or the requirement text
    # Changes from the base values in rules.yaml.
    hands_delta: int = 0
    discards_delta: int = 0
    hand_size_delta: int = 0
    joker_slots_delta: int = 0
    consumable_slots_delta: int = 0
    money_delta: int = 0
    blind_size_mult: float = 1.0  # multiplies every blind's target chips
    balance_chips_mult: bool = False  # Plasma: chips and mult are averaged when scoring
    hand_end_money: int | None = None  # $ per unused hand; None keeps the base rule
    discard_end_money: int | None = None  # $ per unused discard; None keeps the base rule
    earns_interest: bool = True  # False for Green Deck
    starting_consumables: tuple[str, ...] = ()  # ids in tarots.yaml or spectrals.yaml
    starting_vouchers: tuple[str, ...] = ()  # voucher ids in vouchers.yaml, bought at the start
    effect: str | None = None  # deck effect key, see balatro.decks


@dataclass(frozen=True, slots=True)
class AnteDef:
    id: int  # the ante number; 0 means "0 and lower"
    white: float  # base chips, White Stake
    green: float  # base chips, Green Stake or higher
    purple: float  # base chips, Purple Stake or higher
    showdown: bool


@dataclass(frozen=True, slots=True)
class StakeDef:
    id: str
    name: str
    level: int  # game order, 1 = White
    description: str
    unlocks_deck: str | None


@dataclass(frozen=True, slots=True)
class EnhancementDef:
    id: str
    name: str
    text: str
    trigger: str  # scored | held | round_end | none
    chips: float
    mult: float
    x_mult: float
    money: int


@dataclass(frozen=True, slots=True)
class EditionDef:
    id: str
    name: str
    text: str
    chips: float
    mult: float
    x_mult: float
    slot_bonus: int
    cost_joker: int | None
    cost_consumable: int | None
    cost_card: int | None


@dataclass(frozen=True, slots=True)
class SealDef:
    id: str
    name: str
    text: str
    trigger: str  # played_scored | retrigger | final_hand_held | discard
    money: int = 0
    retriggers: int = 0


@dataclass(frozen=True, slots=True)
class StickerDef:
    id: str
    name: str
    text: str
    min_stake: str
    excluded: tuple[str, ...]  # joker ids that cannot take this sticker
    conflicts: tuple[str, ...]  # stickers that cannot be on the same joker
    rounds: int
    money_per_round: int
    price: int | None


@dataclass(frozen=True, slots=True)
class SpectralDef:
    id: str
    name: str
    effect: str  # key into the effect registry
    targets: int = 0  # how many hand cards it acts on (the maximum when up_to)
    up_to: bool = False  # "up to N": 1..targets cards may be selected
    text: str = ""  # what it does, shown by the CLI


@dataclass(frozen=True, slots=True)
class PackDef:
    id: str
    name: str  # shown to the player: "Jumbo Buffoon Pack"
    kind: str  # arcana | celestial | standard | buffoon | spectral
    size: str  # normal | jumbo | mega
    cost: int
    shown: int  # cards shown when the pack opens
    picks: int  # how many of them can be taken
    weight: float  # offer weight when the shop draws a pack


@dataclass(frozen=True, slots=True)
class VoucherDef:
    id: str
    name: str
    tier: str  # base | upgraded
    unlock: str  # "start" or the unlock condition text
    text: str
    upgrade_of: str | None = None  # base voucher id, for upgraded vouchers
    notes: str = ""


@dataclass(frozen=True, slots=True)
class TagDef:
    """A skip tag (tags.yaml). `effect` is a key; see balatro/tags.py for the applied ones."""

    id: str
    name: str
    description: str
    min_ante: int  # first ante the tag can be offered in
    effect: str


@dataclass(frozen=True, slots=True)
class ShopDef:
    """Single record from shop.yaml, not an id-keyed mapping."""

    random_slots: int
    pack_slots: int
    voucher_slots: int
    joker_weight: int
    tarot_weight: int
    planet_weight: int
    spectral_weight_ghost: int
    common_weight: int
    uncommon_weight: int
    rare_weight: int
    tarot_merchant_weight: float
    tarot_tycoon_weight: float
    planet_merchant_weight: float
    planet_tycoon_weight: float
    reroll_base_cost: int
    reroll_increase: int
    tarot_cost: int
    planet_cost: int
    spectral_cost: int
    voucher_cost: int
    # Playing cards from Standard packs (packs.py). Percent chances, unverified: see shop.yaml.
    pack_card_enhance_pct: float
    pack_card_seal_pct: float
    pack_card_edition_pct: float


@dataclass(frozen=True, slots=True)
class ContentBundle:
    """Everything loaded from src/balatro/data, before cross-reference checks."""

    rules: RulesDef
    hands: dict[str, HandDef] = field(default_factory=dict)
    planets: dict[str, PlanetDef] = field(default_factory=dict)
    tarots: dict[str, TarotDef] = field(default_factory=dict)
    jokers: dict[str, JokerDef] = field(default_factory=dict)
    blinds: dict[str, BlindDef] = field(default_factory=dict)
    enhancements: dict[str, EnhancementDef] = field(default_factory=dict)
    editions: dict[str, EditionDef] = field(default_factory=dict)
    seals: dict[str, SealDef] = field(default_factory=dict)
    stickers: dict[str, StickerDef] = field(default_factory=dict)
    antes: dict[int, AnteDef] = field(default_factory=dict)
    stakes: dict[str, StakeDef] = field(default_factory=dict)
    decks: dict[str, DeckDef] = field(default_factory=dict)
    spectrals: dict[str, SpectralDef] = field(default_factory=dict)
    packs: dict[str, PackDef] = field(default_factory=dict)
    vouchers: dict[str, VoucherDef] = field(default_factory=dict)
    tags: dict[str, TagDef] = field(default_factory=dict)
    shop: ShopDef | None = None
