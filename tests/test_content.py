from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from balatro.blinds import target_chips
from balatro.content.loader import DATA_DIR, ContentError, load_bundle, load_content, validate
from balatro.enums import BlindKind
from balatro.jokers import JOKER_CLASSES


def test_real_content_loads_and_validates():
    store = load_content()
    report = validate(load_bundle())
    assert report.ok, report.errors
    assert len(store.hands) == 12
    assert len(store.planets) == 12


def test_planets_point_at_real_hands():
    bundle = load_bundle()
    assert all(p.hand in bundle.hands for p in bundle.planets.values())
    assert bundle.planets["mercury"].hand == "pair"


def test_unimplemented_effects_are_warnings_not_errors():
    report = validate(load_bundle(), known_effects=frozenset())
    assert report.ok
    assert any("planets:mercury" in w for w in report.warnings)


def test_all_150_base_jokers_are_loaded_and_valid():
    bundle = load_bundle()
    assert len(bundle.jokers) == 150
    assert sum(j.rarity == "legendary" for j in bundle.jokers.values()) == 5
    assert report_ok(bundle)


def test_uncopyable_jokers_match_the_list():
    bundle = load_bundle()
    uncopyable = {j.name for j in bundle.jokers.values() if not j.copyable}
    assert len(uncopyable) == 29
    assert "Pareidolia" in uncopyable and "Splash" in uncopyable
    assert "Blueprint" not in uncopyable and "Brainstorm" not in uncopyable


def test_implemented_jokers_match_registered_classes():
    bundle = load_bundle()
    implemented = {j.id for j in bundle.jokers.values() if j.status == "implemented"}
    assert implemented == set(JOKER_CLASSES)
    assert {"joker", "blueprint", "brainstorm"} <= implemented


def report_ok(bundle):
    return validate(bundle).ok


def test_target_chips_for_small_and_big_blind():
    store = load_content()
    assert target_chips(store, 1, BlindKind.SMALL) == 300
    assert target_chips(store, 1, BlindKind.BIG) == 450


def test_bad_reference_is_an_error():
    bundle = load_bundle()
    bad = replace(
        bundle, planets={**bundle.planets, "x": replace(bundle.planets["mercury"], hand="nope")}
    )
    assert not validate(bad).ok


def test_duplicate_yaml_key_is_rejected(tmp_path: Path):
    for name in (
        "rules.yaml",
        "hands.yaml",
        "planets.yaml",
        "tarots.yaml",
        "jokers.yaml",
        "blinds.yaml",
        "enhancements.yaml",
        "editions.yaml",
    ):
        (tmp_path / name).write_text((DATA_DIR / name).read_text(encoding="utf-8"))
    text = (tmp_path / "planets.yaml").read_text(encoding="utf-8")
    (tmp_path / "planets.yaml").write_text(text + "\npluto: {name: Again, hand: pair}\n")
    with pytest.raises(ContentError, match="duplicate key 'pluto'"):
        load_bundle(tmp_path)


def test_unknown_and_missing_fields_are_reported(tmp_path: Path):
    for name in (
        "rules.yaml",
        "hands.yaml",
        "planets.yaml",
        "tarots.yaml",
        "jokers.yaml",
        "blinds.yaml",
        "enhancements.yaml",
        "editions.yaml",
    ):
        (tmp_path / name).write_text((DATA_DIR / name).read_text(encoding="utf-8"))
    (tmp_path / "planets.yaml").write_text("mars: {name: Mars, hnad: pair}\n")
    with pytest.raises(ContentError, match="unknown field"):
        load_bundle(tmp_path)


def test_blind_antes_and_stakes_data_counts():
    bundle = load_bundle()
    assert len(bundle.blinds) == 30  # 2 blinds, 23 bosses, 5 showdown bosses
    assert sum(b.showdown for b in bundle.blinds.values()) == 5
    assert len(bundle.antes) == 40  # antes 0 to 39
    assert sorted(a.id for a in bundle.antes.values() if a.showdown) == [8, 16, 24, 32]
    assert [s.level for s in bundle.stakes.values()] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert bundle.stakes["red"].unlocks_deck == "Zodiac Deck"
    assert bundle.stakes["purple"].unlocks_deck is None


def test_boss_min_ante_and_showdown_values_match_the_source():
    bundle = load_bundle()
    assert bundle.blinds["the_ox"].min_ante == 6
    assert bundle.blinds["the_wall"].chips_multiplier == 4.0
    assert bundle.blinds["violet_vessel"].chips_multiplier == 6.0
    assert all(b.min_ante == 8 for b in bundle.blinds.values() if b.showdown)
    assert bundle.antes[5].purple == 25000
