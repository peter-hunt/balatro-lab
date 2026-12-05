"""Id-keyed lookup for loaded content. The engine receives a ContentStore, never raw files."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from balatro.content.schema import (
    AnteDef,
    BlindDef,
    ContentBundle,
    DeckDef,
    EditionDef,
    EnhancementDef,
    HandDef,
    JokerDef,
    PackDef,
    PlanetDef,
    RulesDef,
    SealDef,
    ShopDef,
    SpectralDef,
    StakeDef,
    StickerDef,
    TagDef,
    TarotDef,
    VoucherDef,
)

T = TypeVar("T")


@dataclass(slots=True)
class Registry(Generic[T]):
    """Unique-id mapping for one category, e.g. all planets."""

    name: str
    _items: dict[str, T] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, name: str, items: Mapping[str, T]) -> Registry[T]:
        return cls(name=name, _items=dict(items))

    def register(self, item_id: str, item: T) -> None:
        if item_id in self._items:
            raise ValueError(f"duplicate {self.name} id {item_id!r}")
        self._items[item_id] = item

    def get(self, item_id: str) -> T:
        try:
            return self._items[item_id]
        except KeyError:
            raise KeyError(f"unknown {self.name} id {item_id!r}") from None

    def __getitem__(self, item_id: str) -> T:
        return self.get(item_id)

    def __contains__(self, item_id: object) -> bool:
        return item_id in self._items

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def values(self) -> list[T]:
        return list(self._items.values())


@dataclass(frozen=True, slots=True)
class ContentStore:
    rules: RulesDef
    hands: Registry[HandDef]
    planets: Registry[PlanetDef]
    tarots: Registry[TarotDef]
    jokers: Registry[JokerDef]
    blinds: Registry[BlindDef]
    enhancements: Registry[EnhancementDef]
    editions: Registry[EditionDef]
    seals: Registry[SealDef]
    stickers: Registry[StickerDef]
    antes: Mapping[int, AnteDef]  # keyed by ante number, not by string id
    stakes: Registry[StakeDef]
    decks: Registry[DeckDef]
    spectrals: Registry[SpectralDef]
    packs: Registry[PackDef]
    vouchers: Registry[VoucherDef]
    tags: Registry[TagDef]
    shop: ShopDef | None = None

    @staticmethod
    def from_bundle(bundle: ContentBundle) -> ContentStore:
        return ContentStore(
            rules=bundle.rules,
            hands=Registry.from_mapping("hand", bundle.hands),
            planets=Registry.from_mapping("planet", bundle.planets),
            tarots=Registry.from_mapping("tarot", bundle.tarots),
            jokers=Registry.from_mapping("joker", bundle.jokers),
            blinds=Registry.from_mapping("blind", bundle.blinds),
            enhancements=Registry.from_mapping("enhancement", bundle.enhancements),
            editions=Registry.from_mapping("edition", bundle.editions),
            seals=Registry.from_mapping("seal", bundle.seals),
            stickers=Registry.from_mapping("sticker", bundle.stickers),
            antes=dict(bundle.antes),
            stakes=Registry.from_mapping("stake", bundle.stakes),
            decks=Registry.from_mapping("deck", bundle.decks),
            spectrals=Registry.from_mapping("spectral", bundle.spectrals),
            packs=Registry.from_mapping("pack", bundle.packs),
            vouchers=Registry.from_mapping("voucher", bundle.vouchers),
            tags=Registry.from_mapping("tag", bundle.tags),
            shop=bundle.shop,
        )


# Effect keys referenced from data -> implementation. Filled in as effects are written.
EffectFn = Callable[..., object]
EFFECTS: dict[str, EffectFn] = {}
