"""Read src/balatro/data/*.yaml into a ContentBundle, validate it, and build a ContentStore.

Loading fails on:
  - duplicate keys in a YAML mapping (PyYAML would silently keep the last one)
  - unknown or missing fields, and wrong value types, reported with file and field
  Validation (cross-references) collects every problem before failing.

Reported as warnings, not errors: effect keys with no implementation yet. Content can be written
ahead of the code that uses it.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from types import NoneType, UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints

import yaml

from balatro.consumables import IMPLEMENTED_PLANET_EFFECTS
from balatro.content.registry import EFFECTS, ContentStore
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
from balatro.decks import IMPLEMENTED_EFFECTS as IMPLEMENTED_DECK_EFFECTS
from balatro.decks import apply_deck_rules
from balatro.jokers import JOKER_CLASSES
from balatro.state import RunRules
from balatro.tags import IMPLEMENTED_EFFECTS as IMPLEMENTED_TAG_EFFECTS

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
BLIND_KINDS = frozenset({"small", "big", "boss"})
JOKER_RARITIES = frozenset({"common", "uncommon", "rare", "legendary"})
ENHANCEMENT_TRIGGERS = frozenset({"scored", "held", "round_end", "none"})
SEAL_TRIGGERS = frozenset({"played_scored", "retrigger", "final_hand_held", "discard"})
STAKES_ORDER = {
    "white": 1,
    "red": 2,
    "green": 3,
    "black": 4,
    "blue": 5,
    "purple": 6,
    "orange": 7,
    "gold": 8,
}
STAKES = frozenset(STAKES_ORDER)
JOKER_EFFECT_TYPES = frozenset(
    {"mult", "chips", "chips_mult", "xmult", "money", "retrigger", "misc"}
)
JOKER_TRIGGERS = frozenset(
    {
        "independent",
        "on_scored",
        "on_held",
        "on_discard",
        "on_played",
        "on_blind_select",
        "on_other_jokers",
        "mixed",
        "none",
    }
)


class ContentError(Exception):
    """Raised for files that cannot be read, or for records that break a rule."""


@dataclass(slots=True)
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys."""


def _construct_mapping_no_duplicates(
    loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in seen:
            raise ContentError(f"duplicate key {key!r} (line {key_node.start_mark.line + 1})")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping_no_duplicates
)


def _read_yaml(path: Path) -> Any:
    if not path.exists():
        raise ContentError(f"missing content file {path}")
    try:
        with path.open(encoding="utf-8") as fh:
            return yaml.load(fh, Loader=_StrictLoader)  # noqa: S506 (strict SafeLoader subclass)
    except yaml.YAMLError as exc:
        raise ContentError(f"{path}: invalid YAML: {exc}") from exc


def _coerce(value: Any, hint: Any, where: str) -> Any:
    origin = get_origin(hint)
    if origin is UnionType or origin is Union:
        args = get_args(hint)
        if value is None and NoneType in args:
            return None
        (inner,) = [a for a in args if a is not NoneType]
        return _coerce(value, inner, where)
    if origin is dict:
        if not isinstance(value, dict):
            raise ContentError(f"{where}: expected a mapping, got {type(value).__name__}")
        key_hint, val_hint = get_args(hint)
        return {
            _coerce(k, key_hint, f"{where}.<key>"): _coerce(v, val_hint, f"{where}.{k}")
            for k, v in value.items()
        }
    if origin is tuple:
        if not isinstance(value, list):
            raise ContentError(f"{where}: expected a list, got {type(value).__name__}")
        (elem,) = get_args(hint)[:1]
        return tuple(_coerce(v, elem, f"{where}[{i}]") for i, v in enumerate(value))
    if hint is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ContentError(f"{where}: expected a number, got {value!r}")
        return float(value)
    if hint is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ContentError(f"{where}: expected an integer, got {value!r}")
        return value
    if hint is str:
        if not isinstance(value, str):
            raise ContentError(f"{where}: expected a string, got {value!r}")
        return value
    if hint is bool:
        if not isinstance(value, bool):
            raise ContentError(f"{where}: expected true or false, got {value!r}")
        return value
    raise ContentError(f"{where}: unsupported field type {hint!r}")


def _build(cls: type[Any], raw: Any, where: str, key: str | None = None) -> Any:
    """Build a dataclass from a YAML mapping. `key` fills the `id` field if the class has one."""
    if not isinstance(raw, dict):
        raise ContentError(f"{where}: expected a mapping, got {type(raw).__name__}")
    hints = get_type_hints(cls)
    fields = [f for f in dataclasses.fields(cls) if f.name != "id"]
    known = {f.name for f in fields}
    unknown = set(raw) - known
    if unknown:
        raise ContentError(f"{where}: unknown field(s) {sorted(unknown)}")

    kwargs: dict[str, Any] = {}
    if any(f.name == "id" for f in dataclasses.fields(cls)):
        kwargs["id"] = key
    for f in fields:
        here = f"{where}.{f.name}"
        if f.name in raw:
            kwargs[f.name] = _coerce(raw[f.name], hints[f.name], here)
        elif f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
            raise ContentError(f"{where}: missing required field {f.name!r}")
    return cls(**kwargs)


def _records(path: Path, cls: type[Any]) -> dict[Any, Any]:
    raw = _read_yaml(path)
    if not isinstance(raw, dict):
        raise ContentError(f"{path}: top level must be a mapping of id -> record")
    return {key: _build(cls, value, f"{path.name}:{key}", key=key) for key, value in raw.items()}


def load_bundle(data_dir: Path = DATA_DIR) -> ContentBundle:
    """Parse every content file. Does not run cross-reference checks."""
    rules_raw = _read_yaml(data_dir / "rules.yaml")
    rules = _build(RulesDef, rules_raw, "rules.yaml")
    return ContentBundle(
        rules=rules,
        hands=_records(data_dir / "hands.yaml", HandDef),
        planets=_records(data_dir / "planets.yaml", PlanetDef),
        tarots=_records(data_dir / "tarots.yaml", TarotDef),
        jokers=_records(data_dir / "jokers.yaml", JokerDef),
        blinds=_records(data_dir / "blinds.yaml", BlindDef),
        enhancements=_records(data_dir / "enhancements.yaml", EnhancementDef),
        editions=_records(data_dir / "editions.yaml", EditionDef),
        seals=_records(data_dir / "seals.yaml", SealDef),
        stickers=_records(data_dir / "stickers.yaml", StickerDef),
        antes=_records(data_dir / "antes.yaml", AnteDef),
        stakes=_records(data_dir / "stakes.yaml", StakeDef),
        decks=_records(data_dir / "decks.yaml", DeckDef),
        spectrals=_records(data_dir / "spectrals.yaml", SpectralDef),
        packs=_records(data_dir / "packs.yaml", PackDef),
        vouchers=_records(data_dir / "vouchers.yaml", VoucherDef),
        tags=_records(data_dir / "tags.yaml", TagDef),
        shop=_build(ShopDef, _read_yaml(data_dir / "shop.yaml"), "shop.yaml"),
    )


def known_effect_keys() -> frozenset[str]:
    """Effect keys that have an implementation: registered effect functions and joker classes."""
    from balatro import bosses, consumables  # deferred: both import the content layer

    boss_keys = frozenset(
        effect
        for effect in _boss_effect_keys()
        if effect.split(".", 1)[1] not in bosses.NOT_IMPLEMENTED_BOSSES
    )
    return (
        frozenset(EFFECTS)
        | frozenset(JOKER_CLASSES)
        | IMPLEMENTED_DECK_EFFECTS
        | IMPLEMENTED_TAG_EFFECTS
        | IMPLEMENTED_PLANET_EFFECTS
        | consumables.IMPLEMENTED_TAROTS
        | consumables.IMPLEMENTED_SPECTRALS
        | boss_keys
    )


def _boss_effect_keys() -> tuple[str, ...]:
    """The effect keys blinds.yaml names (boss.<id> and showdown.<id>), for the boss blinds."""
    blinds_raw = _read_yaml(DATA_DIR / "blinds.yaml")
    return tuple(
        blind["effect"]
        for blind in blinds_raw.values()
        if isinstance(blind, dict) and blind.get("effect")
    )


def validate(
    bundle: ContentBundle, known_effects: frozenset[str] | None = None
) -> ValidationReport:
    """Cross-reference checks. Errors break loading; warnings flag unimplemented effects."""
    effects = known_effect_keys() if known_effects is None else known_effects
    report = ValidationReport()
    rules = bundle.rules

    if len(rules.ante_base_chips) != rules.max_ante:
        report.errors.append(
            f"rules: ante_base_chips has {len(rules.ante_base_chips)} entries, "
            f"max_ante is {rules.max_ante}"
        )
    for index, chips in enumerate(rules.ante_base_chips, start=1):
        ante = bundle.antes.get(index)
        if ante is None:
            report.errors.append(f"antes: no record for ante {index}")
        elif ante.white != chips:
            report.errors.append(
                f"rules: ante_base_chips[{index - 1}] is {chips}, "
                f"antes:{index} white is {ante.white}"
            )
    for hand_id in rules.hand_hierarchy:
        if hand_id not in bundle.hands:
            report.errors.append(f"rules: hand_hierarchy names unknown hand {hand_id!r}")
    missing = set(bundle.hands) - set(rules.hand_hierarchy)
    if missing:
        report.errors.append(f"rules: hand_hierarchy is missing {sorted(missing)}")

    for pid, planet in bundle.planets.items():
        if planet.hand not in bundle.hands:
            report.errors.append(f"planets:{pid}: unknown hand {planet.hand!r}")
        if planet.requires_played is not None and planet.requires_played not in bundle.hands:
            report.errors.append(
                f"planets:{pid}: requires_played names unknown hand {planet.requires_played!r}"
            )
    for bid, blind in bundle.blinds.items():
        if blind.kind not in BLIND_KINDS:
            report.errors.append(
                f"blinds:{bid}: kind {blind.kind!r} is not one of {sorted(BLIND_KINDS)}"
            )
        if blind.effect is not None and blind.effect not in effects:
            report.warnings.append(f"blinds:{bid}: effect {blind.effect!r} not implemented")

    for tid, tag in bundle.tags.items():
        if tag.min_ante < 1:
            report.errors.append(f"tags:{tid}: min_ante must be at least 1")
        if tag.effect not in effects:
            report.warnings.append(f"tags:{tid}: effect {tag.effect!r} not implemented")

    for section, records in (
        ("planets", bundle.planets),
        ("tarots", bundle.tarots),
        ("spectrals", bundle.spectrals),
    ):
        for rid, record in records.items():
            if record.effect not in effects:
                report.warnings.append(f"{section}:{rid}: effect {record.effect!r} not implemented")

    for eid, enh in bundle.enhancements.items():
        if enh.trigger not in ENHANCEMENT_TRIGGERS:
            report.errors.append(f"enhancements:{eid}: trigger {enh.trigger!r} is not recognised")
    for sid, seal in bundle.seals.items():
        if seal.trigger not in SEAL_TRIGGERS:
            report.errors.append(f"seals:{sid}: trigger {seal.trigger!r} is not recognised")
    if set(bundle.stakes) != STAKES:
        report.errors.append(
            f"stakes.yaml: must list exactly {sorted(STAKES)}, got {sorted(bundle.stakes)}"
        )
    deck_names = {deck.name for deck in bundle.decks.values()}
    for sid, stake in bundle.stakes.items():
        if stake.id in STAKES and STAKES_ORDER.get(stake.id) != stake.level:
            report.errors.append(f"stakes:{sid}: level {stake.level} is out of game order")
        if stake.unlocks_deck is not None and stake.unlocks_deck not in deck_names:
            report.errors.append(
                f"stakes:{sid}: unlocks_deck {stake.unlocks_deck!r} is not a deck name "
                "in decks.yaml"
            )
    for did, deck in bundle.decks.items():
        where = f"decks:{did}"
        for vid in deck.starting_vouchers:
            if vid not in bundle.vouchers or bundle.vouchers[vid].tier != "base":
                report.errors.append(f"{where}: starting voucher {vid!r} is not a base voucher")
        try:
            apply_deck_rules(RunRules.from_content(rules), deck)
        except ValueError as exc:
            report.errors.append(f"{where}: {exc}")
        if deck.effect is not None and deck.effect not in effects:
            report.warnings.append(f"{where}: effect {deck.effect!r} not implemented")
    for aid, ante in bundle.antes.items():
        if ante.id < 0:
            report.errors.append(f"antes:{aid}: ante number must be 0 or higher")
    for kid, sticker in bundle.stickers.items():
        where = f"stickers:{kid}"
        if sticker.min_stake not in STAKES:
            report.errors.append(f"{where}: min_stake {sticker.min_stake!r} is not a stake")
        for jid in sticker.excluded:
            if jid not in bundle.jokers:
                report.errors.append(f"{where}: excluded joker {jid!r} is unknown")
        for other in sticker.conflicts:
            if other not in bundle.stickers:
                report.errors.append(f"{where}: conflicts with unknown sticker {other!r}")
            elif kid not in bundle.stickers[other].conflicts:
                report.errors.append(f"{where}: conflict with {other!r} is not symmetric")

    _validate_shop(bundle, report)

    for jid, joker in bundle.jokers.items():
        where = f"jokers:{jid}"
        if joker.rarity not in JOKER_RARITIES:
            report.errors.append(
                f"{where}: rarity {joker.rarity!r} is not one of {sorted(JOKER_RARITIES)}"
            )
        if (joker.cost is None) != (joker.rarity == "legendary"):
            report.errors.append(f"{where}: cost must be set for every rarity except legendary")
        if joker.effect_type not in JOKER_EFFECT_TYPES:
            report.errors.append(f"{where}: effect_type {joker.effect_type!r} is not recognised")
        if joker.trigger not in JOKER_TRIGGERS:
            report.errors.append(f"{where}: trigger {joker.trigger!r} is not recognised")
        if joker.status not in {"planned", "implemented"}:
            report.errors.append(f"{where}: status must be planned or implemented")
        if joker.status == "implemented" and joker.impl not in JOKER_CLASSES:
            report.errors.append(
                f"{where}: marked implemented but no class {joker.impl!r} is registered"
            )
        if joker.status == "planned" and joker.impl is not None:
            report.errors.append(f"{where}: has impl {joker.impl!r} but status is planned")
    return report


PACK_KINDS = frozenset({"arcana", "celestial", "standard", "buffoon", "spectral"})
PACK_SIZES = {"normal": (3, 1, 1), "jumbo": (5, 1, 1), "mega": (5, 2, 2)}


def _validate_shop(bundle: ContentBundle, report: ValidationReport) -> None:
    """Checks for shop.yaml, packs.yaml and vouchers.yaml."""
    for pid, pack in bundle.packs.items():
        where = f"packs:{pid}"
        if pack.kind not in PACK_KINDS:
            report.errors.append(f"{where}: kind {pack.kind!r} is not recognised")
        if pack.size not in PACK_SIZES:
            report.errors.append(f"{where}: size {pack.size!r} is not normal, jumbo or mega")
        if pack.picks > pack.shown:
            report.errors.append(f"{where}: picks {pack.picks} is more than shown {pack.shown}")
        if pack.weight <= 0 or pack.cost <= 0:
            report.errors.append(f"{where}: cost and weight must be positive")
    kinds = {(p.kind, p.size) for p in bundle.packs.values()}
    expected = {(k, s) for k in PACK_KINDS for s in PACK_SIZES}
    if kinds != expected:
        report.errors.append(
            f"packs.yaml: needs every kind and size, missing {sorted(expected - kinds)}"
        )
    for vid, voucher in bundle.vouchers.items():
        where = f"vouchers:{vid}"
        if voucher.tier not in {"base", "upgraded"}:
            report.errors.append(f"{where}: tier {voucher.tier!r} is not base or upgraded")
        if voucher.tier == "upgraded":
            base = bundle.vouchers.get(voucher.upgrade_of or "")
            if base is None or base.tier != "base":
                report.errors.append(f"{where}: upgrade_of must name a base voucher")
        elif voucher.upgrade_of is not None:
            report.errors.append(f"{where}: a base voucher cannot have upgrade_of")
    if bundle.shop is None:
        report.errors.append("shop.yaml: missing")
    elif bundle.shop.reroll_base_cost < 0 or bundle.shop.reroll_increase < 0:
        report.errors.append("shop.yaml: reroll costs cannot be negative")


def load_content(data_dir: Path = DATA_DIR) -> ContentStore:
    """Load, validate, and build the store. Raises ContentError listing every error."""
    bundle = load_bundle(data_dir)
    report = validate(bundle)
    if not report.ok:
        raise ContentError("content validation failed:\n  " + "\n  ".join(report.errors))
    return ContentStore.from_bundle(bundle)
