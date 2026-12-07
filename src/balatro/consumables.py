"""Planet, tarot and spectral effects. Each function returns a new RunState.

A consumable is used from a consumable slot (UseConsumable, engine.py), or taken from a pack
(packs.py). Tarots and spectrals act on hand cards at the positions in `targets`. Their target
counts come from content (`targets`, and `up_to` for "up to N" cards: at least one is needed).

Wiki rules used (balatrowiki.org, Tarot Cards and Spectral Cards, checked 2026-12-04):
  - Strength: an Ace becomes a 2 (rank wraps from Ace to 2).
  - The Hanged Man: destroyed cards leave the run's deck for good.
  - Death: the left card (lower hand position) becomes a copy of the right one.
  - Cryptid: copies keep enhancement, edition and seal.
  - Familiar, Grim, Incantation: one random hand card is destroyed, then the cards are added to
    the hand and to the run's deck.

Decisions where the wiki is silent (noted here so they can be changed):
  - "Up to N" targets allow 1..N cards. 0 is not allowed.
  - Immolate needs 5 cards in hand; the random-destroy spectrals need at least one.
  - A tarot or planet used from a full slot frees its own slot first, so creation effects can use
    it. Creation effects create only what fits.
  - Enhanced cards made by Familiar, Grim and Incantation take a random enhancement except Stone.
  - Converted and created cards carry no debuff; boss debuffs are applied on the next draw.

Joker effects (Wheel of Fortune, Judgement, Wraith, Ankh, Hex, Ectoplasm, The Soul) act on
the owned jokers. Their random picks draw from the run's stream, one draw per pick, keyed by ante.
A consumable is an action, not a hook, so it draws directly (as the tarots do) rather than from a
group seed. The wiki names no stream, so the keys are the engine's choice:
  wheel_hit (1 in 4, weights 3:1), wheel_joker (uniform over unedited jokers), wheel_edition
  (Foil 50, Holographic 35, Polychrome 15), judgement_rarity (70 / 25 / 5), judgement_joker,
  wraith_joker (Rare; the plain Joker if every Rare is owned), soul_joker (Legendary), ankh_copy,
  hex_recipient, ectoplasm_joker (uniform over unedited jokers).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from itertools import combinations
from typing import TypeVar

from balatro.cards import Card
from balatro.content.registry import ContentStore
from balatro.content.schema import PlanetDef
from balatro.enums import ConsumableKind, HandType, Rank, Suit
from balatro.jokers import JOKER_CLASSES, NEGATIVE, JokerInstance, joker_slots_total, make_joker
from balatro.rng import stream_key
from balatro.scoring import HandLevel
from balatro.state import (
    RunState,
    consumable_bonuses,
    consumable_capacity,
    consumable_negatives,
    require_round,
)

# Planet effect keys with an implementation. apply_planet dispatches on the planet's hand, so
# every planet's effect key is this one; the loader treats it as implemented.
IMPLEMENTED_PLANET_EFFECTS = frozenset({"planet.level_up"})
HERMIT_CAP = 20
TEMPERANCE_CAP = 50
IMMOLATE_CASH = 20
CREATE_TARO_COUNT = 2
CREATE_PLANET_COUNT = 2
DESTROY_FOR_CASH = 5
ENHANCED_FACE_COUNT = 3
ENHANCED_ACE_COUNT = 2
ENHANCED_NUMBER_COUNT = 4
RANDOM_ENHANCEMENTS = ("bonus", "mult", "wild", "glass", "steel", "gold", "lucky")
RANDOM_EDITIONS = ("foil", "holographic", "polychrome")
SEAL_EFFECTS = {"add_red_seal": "red", "add_blue_seal": "blue", "add_purple_seal": "purple"}
ENHANCE_EFFECTS = {
    "tarot.enhance_lucky": "lucky",
    "tarot.enhance_mult": "mult",
    "tarot.enhance_bonus": "bonus",
    "tarot.enhance_wild": "wild",
    "tarot.enhance_steel": "steel",
    "tarot.enhance_glass": "glass",
    "tarot.enhance_gold": "gold",
    "tarot.enhance_stone": "stone",
}
SUIT_EFFECTS = {
    "tarot.convert_suit_spades": Suit.SPADES,
    "tarot.convert_suit_hearts": Suit.HEARTS,
    "tarot.convert_suit_clubs": Suit.CLUBS,
    "tarot.convert_suit_diamonds": Suit.DIAMONDS,
}

# Effect keys with code. Anything else in content is shown but never legal.
IMPLEMENTED_TAROTS = frozenset(
    {
        "tarot.recreate_last_tarot_or_planet",
        "tarot.create_planets",
        "tarot.create_tarots",
        "tarot.double_money",
        "tarot.increase_rank",
        "tarot.destroy_cards",
        "tarot.convert_left_to_right",
        "tarot.jokers_sell_value_money",
        "tarot.random_joker_edition",
        "tarot.create_joker",
        *ENHANCE_EFFECTS,
        *SUIT_EFFECTS,
    }
)
IMPLEMENTED_SPECTRALS = frozenset(
    {
        "spectral.destroy_random_add_enhanced_faces",
        "spectral.destroy_random_add_enhanced_aces",
        "spectral.destroy_random_add_enhanced_numbers",
        "spectral.add_gold_seal",
        "spectral.add_random_edition_to_card",
        "spectral.convert_hand_to_one_suit",
        "spectral.convert_hand_to_one_rank",
        "spectral.destroy_five_random_gain_20",
        "spectral.copy_selected_card",
        "spectral.upgrade_all_hands_one_level",
        "spectral.create_rare_joker",
        "spectral.create_legendary_joker",
        "spectral.add_negative_to_random_joker",
        "spectral.copy_random_joker_destroy_others",
        "spectral.add_polychrome_to_random_joker_destroy_others",
        *(f"spectral.{seal_key}" for seal_key in SEAL_EFFECTS),
    }
)


# --- kinds and lookups ----------------------------------------------------------------------


def kind_of(store: ContentStore, item_id: str) -> ConsumableKind:
    if item_id in store.planets:
        return ConsumableKind.PLANET
    if item_id in store.tarots:
        return ConsumableKind.TAROT
    if item_id in store.spectrals:
        return ConsumableKind.SPECTRAL
    raise ValueError(f"unknown consumable {item_id!r}")


def effect_of(store: ContentStore, item_id: str) -> str:
    kind = kind_of(store, item_id)
    if kind is ConsumableKind.PLANET:
        return store.planets[item_id].effect
    if kind is ConsumableKind.TAROT:
        return store.tarots[item_id].effect
    return store.spectrals[item_id].effect


def implemented(store: ContentStore, item_id: str) -> bool:
    kind = kind_of(store, item_id)
    if kind is ConsumableKind.PLANET:
        return True
    effect = effect_of(store, item_id)
    if kind is ConsumableKind.TAROT:
        return effect in IMPLEMENTED_TAROTS
    return effect in IMPLEMENTED_SPECTRALS


def target_bounds(store: ContentStore, item_id: str) -> tuple[int, int]:
    """(min, max) hand cards the item acts on. Planets act on no cards."""
    kind = kind_of(store, item_id)
    if kind is ConsumableKind.PLANET:
        return (0, 0)
    if kind is ConsumableKind.TAROT:
        tarot = store.tarots[item_id]
        return ((1 if tarot.up_to else tarot.targets), tarot.targets)
    spectral = store.spectrals[item_id]
    return ((1 if spectral.up_to else spectral.targets), spectral.targets)


def planet_unlocked(state: RunState, planet: PlanetDef) -> bool:
    """Whether this planet may appear in shops or celestial packs in this run.

    A planet with `requires_played` unlocks once that hand type has been played in this run.
    """
    if planet.requires_played is None:
        return True
    return HandType(planet.requires_played) in state.played_hands


def has_room(state: RunState) -> bool:
    return len(state.consumables) < consumable_capacity(state)


# --- hand helpers ---------------------------------------------------------------------------


def _plain(card: Card) -> Card:
    return replace(card, debuffed=False, face_down=False)


def _master_replace(deck_cards: tuple[Card, ...], old: Card, new: Card | None) -> tuple[Card, ...]:
    """Replace one copy of `old` in the run's deck by `new` (or remove it when new is None)."""
    target = _plain(old)
    for index, card in enumerate(deck_cards):
        if card == target:
            rest = deck_cards[:index] + deck_cards[index + 1 :]
            if new is None:
                return rest
            return deck_cards[:index] + (_plain(new),) + deck_cards[index + 1 :]
    return deck_cards


def _set_hand(
    state: RunState, updates: dict[int, Card], *, copies: dict[int, Card] | None = None
) -> RunState:
    """Replace hand cards at the given positions, and the matching cards in the run's deck.

    The Pillar's "played this ante" mark follows the card (wiki, The_Pillar): it survives a change
    of rank, suit, edition or seal and is lost when the enhancement changes. `copies` maps a
    position to the card it was copied from (Death): the new card takes that card's mark."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    hand = list(state.round.hand)
    deck_cards = state.deck_cards
    ante_played = state.ante_played
    for pos, new in updates.items():
        old = _plain(hand[pos])
        if copies is not None and pos in copies:
            marked = _plain(copies[pos]) in ante_played
        else:
            marked = old in ante_played and old.enhancement == new.enhancement
            if old in ante_played:
                ante_played = _without_one(ante_played, old)
        if copies is not None and pos in copies and old in ante_played:
            ante_played = _without_one(ante_played, old)
        if marked:
            ante_played = ante_played + (_plain(new),)
        deck_cards = _master_replace(deck_cards, hand[pos], new)
        hand[pos] = new
    return replace(
        state,
        deck_cards=deck_cards,
        ante_played=ante_played,
        round=replace(state.round, hand=tuple(hand)),
    )


def _without_one(cards: tuple[Card, ...], card: Card) -> tuple[Card, ...]:
    index = cards.index(card)
    return cards[:index] + cards[index + 1 :]


def _remove_hand(state: RunState, positions: tuple[int, ...]) -> RunState:
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    hand = state.round.hand
    deck_cards = state.deck_cards
    for pos in positions:
        deck_cards = _master_replace(deck_cards, hand[pos], None)
    gone = set(positions)
    kept = tuple(card for i, card in enumerate(hand) if i not in gone)
    return replace(state, deck_cards=deck_cards, round=replace(state.round, hand=kept))


def _add_hand(state: RunState, cards: list[Card]) -> RunState:
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    deck_cards = state.deck_cards + tuple(_plain(c) for c in cards)
    hand = state.round.hand + tuple(cards)
    return replace(state, deck_cards=deck_cards, round=replace(state.round, hand=hand))


def _draw(state: RunState, key: str, n: int) -> tuple[int, RunState]:
    index, rng = state.rng.draw_index(key, n)
    return index, replace(state, rng=rng)


def _targets_cards(state: RunState, targets: tuple[int, ...]) -> dict[int, Card]:
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    return {pos: state.round.hand[pos] for pos in targets}


# --- planets --------------------------------------------------------------------------------


def shift_hand_level(
    state: RunState, store: ContentStore, hand_type: HandType, steps: int
) -> RunState:
    """Move a hand's level by `steps` (planets use +1, The Arm uses -1). Never below level 1.

    Chips and mult follow the formula from hands.yaml: base + (level - 1) * per-level increase.
    """
    current = state.hand_levels[hand_type]
    level = max(1, current.level + steps)
    hand_def = store.hands[hand_type.value]
    raised = HandLevel(
        level=level,
        chips=hand_def.base_chips + (level - 1) * hand_def.level_chips,
        mult=hand_def.base_mult + (level - 1) * hand_def.level_mult,
    )
    return replace(state, hand_levels={**state.hand_levels, hand_type: raised})


def apply_planet(state: RunState, store: ContentStore, planet_id: str) -> RunState:
    """Level up the hand this planet points to: +level_chips and +level_mult from hands.yaml."""
    planet = store.planets[planet_id]
    state = shift_hand_level(state, store, HandType(planet.hand), 1)
    # Satellite counts the unique Planet cards used this run (not Black Hole, a Spectral).
    return replace(
        state,
        last_tarot_or_planet=planet_id,
        planets_used=state.planets_used | {planet_id},
    )


def black_hole(state: RunState, store: ContentStore) -> RunState:
    for hand_type in HandType:
        state = shift_hand_level(state, store, hand_type, 1)
    return state


# --- tarots ---------------------------------------------------------------------------------


def _create_tarots(state: RunState, store: ContentStore) -> RunState:
    ids = sorted(store.tarots)
    for _ in range(CREATE_TARO_COUNT):
        if not has_room(state):
            break
        index, state = _draw(state, stream_key("tarot_create", ante=state.ante), len(ids))
        state = replace(state, consumables=state.consumables + (ids[index],))
    return state


def create_random_tarot(state: RunState, store: ContentStore) -> RunState:
    """One random Tarot into a free consumable slot, drawn from the run's stream (8 Ball,
    Hallucination). Does nothing when the slots are full."""
    if not has_room(state) or not store.tarots:
        return state
    ids = sorted(store.tarots)
    index, state = _draw(state, stream_key("tarot_create", ante=state.ante), len(ids))
    return replace(state, consumables=state.consumables + (ids[index],))


def purple_seal_tarots(
    state: RunState, store: ContentStore, discarded: tuple[Card, ...]
) -> RunState:
    """Purple Seal: one random Tarot for each discarded sealed card, while a slot is free.
    Several sealed cards in one discard each give a Tarot (owner's ruling, 2026-12-05; the
    wiki page is silent). Also used for The Hook's forced discards (wiki: The_Hook)."""
    for card in discarded:
        if card.seal == "purple":
            state = create_random_tarot(state, store)
    return state


def blue_seal_planets(state: RunState, store: ContentStore) -> RunState:
    """Blue Seal: when a round is won, each Blue-sealed card still held in hand creates the Planet
    of the round's last played hand, while a consumable slot is free (wiki: Blue_Seal; Planet
    gates do not apply, since that hand type was just played)."""
    r = state.round
    if r is None or not r.hand_types:
        return state
    last = r.hand_types[-1].value
    planet = next((pid for pid in sorted(store.planets) if store.planets[pid].hand == last), None)
    if planet is None:
        return state
    for card in r.hand:
        if card.seal == "blue" and has_room(state):
            state = replace(state, consumables=state.consumables + (planet,))
    return state


def _create_planets(state: RunState, store: ContentStore) -> RunState:
    ids = sorted(p for p in store.planets if planet_unlocked(state, store.planets[p]))
    if not ids:
        return state
    for _ in range(CREATE_PLANET_COUNT):
        if not has_room(state):
            break
        index, state = _draw(state, stream_key("planet_create", ante=state.ante), len(ids))
        state = replace(state, consumables=state.consumables + (ids[index],))
    return state


def _recreate_last(state: RunState, store: ContentStore) -> RunState:
    if state.last_tarot_or_planet is None or not has_room(state):
        return state
    return replace(state, consumables=state.consumables + (state.last_tarot_or_planet,))


def _double_money(state: RunState, store: ContentStore) -> RunState:
    return replace(state, money=state.money + min(state.money, HERMIT_CAP))


def _jokers_sell_money(state: RunState, store: ContentStore) -> RunState:
    from balatro import shop

    total = sum(shop.sell_value(state, store, slot) for slot in range(len(state.jokers)))
    return replace(state, money=state.money + min(total, TEMPERANCE_CAP))


def _increase_rank(state: RunState, store: ContentStore, targets: tuple[int, ...]) -> RunState:
    updates: dict[int, Card] = {}
    for pos, card in _targets_cards(state, targets).items():
        value = card.rank.value + 1
        if value > Rank.ACE.value:  # Ace wraps to 2 (wiki, Strength)
            value = Rank.TWO.value
        updates[pos] = replace(card, rank=Rank(value))
    return _set_hand(state, updates)


def _enhance(state: RunState, targets: tuple[int, ...], enhancement: str) -> RunState:
    return _set_hand(
        state,
        {
            pos: replace(c, enhancement=enhancement)
            for pos, c in _targets_cards(state, targets).items()
        },
    )


def _convert_suit(state: RunState, targets: tuple[int, ...], suit: Suit) -> RunState:
    return _set_hand(
        state, {pos: replace(c, suit=suit) for pos, c in _targets_cards(state, targets).items()}
    )


def _destroy(state: RunState, targets: tuple[int, ...]) -> RunState:
    return _remove_hand(state, targets)


def _death(state: RunState, targets: tuple[int, ...]) -> RunState:
    left, right = sorted(targets)
    source = require_round(state).hand[right]
    target = require_round(state).hand[left]
    # The copy is debuffed when the source is (wiki, Death), and takes its Pillar mark.
    copy = replace(
        target,
        rank=source.rank,
        suit=source.suit,
        enhancement=source.enhancement,
        edition=source.edition,
        seal=source.seal,
        debuffed=source.debuffed,
    )
    return _set_hand(state, {left: copy}, copies={left: source})


# --- spectrals ------------------------------------------------------------------------------


def _random_hand_position(state: RunState, key: str) -> tuple[int, RunState]:
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    return _draw(state, key, len(state.round.hand))


def _destroy_random_add(
    state: RunState, store: ContentStore, ranks: tuple[Rank, ...], count: int
) -> RunState:
    """Destroy one random hand card, then add `count` random enhanced cards of `ranks`."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    pos, state = _random_hand_position(state, stream_key("spectral_destroy", ante=state.ante))
    state = _remove_hand(state, (pos,))
    new_cards: list[Card] = []
    for _ in range(count):
        rank_index, state = _draw(state, stream_key("spectral_rank", ante=state.ante), len(ranks))
        suit_index, state = _draw(state, stream_key("spectral_suit", ante=state.ante), len(Suit))
        enh_index, state = _draw(
            state, stream_key("spectral_enh", ante=state.ante), len(RANDOM_ENHANCEMENTS)
        )
        new_cards.append(
            Card(
                ranks[rank_index],
                list(Suit)[suit_index],
                enhancement=RANDOM_ENHANCEMENTS[enh_index],
            )
        )
    return _add_hand(state, new_cards)


_FACES = (Rank.JACK, Rank.QUEEN, Rank.KING)
_ACES = (Rank.ACE,)
_NUMBERS = tuple(r for r in Rank if Rank.TWO.value <= r.value <= Rank.TEN.value)


def _convert_hand(state: RunState, *, suit: Suit | None, rank: Rank | None) -> RunState:
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    updates: dict[int, Card] = {}
    for pos in range(len(state.round.hand)):
        card = state.round.hand[pos]
        updates[pos] = replace(
            card,
            suit=suit if suit is not None else card.suit,
            rank=rank if rank is not None else card.rank,
        )
    return _set_hand(state, updates)


T = TypeVar("T")


def _random_suit_or_rank(
    state: RunState, store: ContentStore, key: str, options: tuple[T, ...]
) -> tuple[T, RunState]:
    index, state = _draw(state, stream_key(key, ante=state.ante), len(options))
    return options[index], state


def _sigil(state: RunState, store: ContentStore) -> RunState:
    suit, state = _random_suit_or_rank(state, store, "sigil", tuple(Suit))
    return _convert_hand(state, suit=suit, rank=None)


def _ouija(state: RunState, store: ContentStore) -> RunState:
    rank, state = _random_suit_or_rank(state, store, "ouija", tuple(Rank))
    state = _convert_hand(state, suit=None, rank=rank)
    return replace(state, rules=replace(state.rules, hand_size=state.rules.hand_size - 1))


def _immolate(state: RunState, store: ContentStore) -> RunState:
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    chosen: list[int] = []
    positions = list(range(len(state.round.hand)))
    for _ in range(DESTROY_FOR_CASH):
        index, state = _draw(state, stream_key("immolate", ante=state.ante), len(positions))
        chosen.append(positions.pop(index))
    state = _remove_hand(state, tuple(sorted(chosen)))
    return replace(state, money=state.money + IMMOLATE_CASH)


def _copy_selected(state: RunState, targets: tuple[int, ...]) -> RunState:
    card = require_round(state).hand[targets[0]]
    # Cryptid: both copies are debuffed when the card is, and carry its Pillar mark (wiki).
    if _plain(card) in state.ante_played:
        state = replace(state, ante_played=state.ante_played + (_plain(card),) * 2)
    return _add_hand(state, [replace(card), replace(card)])


def _random_edition(state: RunState, targets: tuple[int, ...]) -> RunState:
    index, state = _draw(state, stream_key("aura", ante=state.ante), len(RANDOM_EDITIONS))
    edition = RANDOM_EDITIONS[index]
    return _set_hand(
        state,
        {pos: replace(c, edition=edition) for pos, c in _targets_cards(state, targets).items()},
    )


def _seal(state: RunState, targets: tuple[int, ...], seal: str) -> RunState:
    return _set_hand(
        state, {pos: replace(c, seal=seal) for pos, c in _targets_cards(state, targets).items()}
    )


def _gold_seal(state: RunState, targets: tuple[int, ...]) -> RunState:
    return _seal(state, targets, "gold")


# --- jokers ---------------------------------------------------------------------------------

WHEEL_HIT_WEIGHTS = (3.0, 1.0)  # Wheel of Fortune: "1 in 4" (index 1 is the hit)
WHEEL_HIT_WEIGHTS_DOUBLED = (2.0, 2.0)  # with Oops! All 6s: "2 in 4"
WHEEL_EDITIONS = (("foil", 50.0), ("holographic", 35.0), ("polychrome", 15.0))  # wiki weights
ECTOPLASM_FIRST_DROP = 1  # hand size lost by the first use; each later use loses one more
JOKER_ROOM_EFFECTS = frozenset(
    {
        "tarot.create_joker",
        "spectral.create_rare_joker",
        "spectral.create_legendary_joker",
        "spectral.copy_random_joker_destroy_others",
    }
)
BASE_JOKER_EFFECTS = frozenset(
    {
        "tarot.random_joker_edition",
        "spectral.add_negative_to_random_joker",
        "spectral.add_polychrome_to_random_joker_destroy_others",
    }
)


def _joker_room(state: RunState) -> bool:
    return len(state.jokers) < joker_slots_total(state.rules.joker_slots, state.jokers)


def _is_eternal(joker: JokerInstance) -> bool:
    return "eternal" in joker.stickers


def _base_joker_slots(state: RunState) -> list[int]:
    """Jokers with no edition: the only ones Wheel, Hex and Ectoplasm can change (wiki)."""
    return [slot for slot, joker in enumerate(state.jokers) if joker.edition == "base"]


def _copy_of(source: JokerInstance) -> JokerInstance:
    """A copy as Ankh makes it: scaling, stickers and sell bonus kept; Negative removed; a copy of
    Invisible Joker starts its counter at 0 (wiki, Invisible Joker)."""
    return replace(
        source,
        edition="base" if source.edition == NEGATIVE else source.edition,
        counter=0 if source.id == "invisible_joker" else source.counter,
    )


def _joker_pool(
    store: ContentStore, rarity: str, excluded: set[str], *, extinct: bool = False
) -> list[str]:
    """Implemented jokers of one rarity, in content order. Legendary jokers are not in the shop
    pool (they have no shop cost), so they are listed here directly."""
    from balatro import shop  # deferred: shop imports this module

    if rarity == "legendary":
        ids = [jid for jid in store.jokers if store.jokers[jid].rarity == rarity]
    else:
        ids = shop.joker_pool(store, rarity, set(), extinct=extinct)
    return [jid for jid in ids if jid in JOKER_CLASSES and jid not in excluded]


def _create_joker(
    state: RunState, store: ContentStore, rarities: tuple[str, ...], key: str
) -> RunState:
    """Create one joker into a free joker slot. Jokers already owned are skipped unless Showman is
    held. When no joker of the rarity is left, the plain Joker is created (wiki, Wraith; the shop
    does the same); for Legendary, with none left unowned, a duplicate. Nothing happens with no
    room. Gros Michel and Cavendish follow the run's extinction flag."""
    from balatro import shop  # deferred: shop imports this module

    if not _joker_room(state):
        return state
    owned = set() if shop.passive_mods(state, store).showman else {j.id for j in state.jokers}
    extinct = state.gros_michel_extinct
    pool: list[str] = []
    for rarity in rarities:
        pool = _joker_pool(store, rarity, owned, extinct=extinct)
        if pool:
            break
    if not pool and rarities[-1] == "legendary":
        pool = _joker_pool(store, "legendary", set(), extinct=extinct)
    if not pool:
        pool = ["joker"]
    index, state = _draw(state, stream_key(key, ante=state.ante), len(pool))
    return replace(state, jokers=state.jokers + (make_joker(pool[index]),))


def _wheel_of_fortune(state: RunState, store: ContentStore) -> RunState:
    """1 in 4: a random Joker with no edition gets Foil (50), Holographic (35) or Polychrome (15).
    The card is used either way."""
    eligible = _base_joker_slots(state)
    if not eligible:
        return state
    from balatro import shop  # deferred: shop imports this module

    # Oops! All 6s makes the 1 in 4 a 2 in 4 (design.md Q14: every listed probability).
    doubled = shop.passive_mods(state, store).odds_doubled
    weights = WHEEL_HIT_WEIGHTS_DOUBLED if doubled else WHEEL_HIT_WEIGHTS
    hit, rng = state.rng.draw_weighted(stream_key("wheel_hit", ante=state.ante), weights)
    state = replace(state, rng=rng)
    if hit != 1:
        return state
    pick, state = _draw(state, stream_key("wheel_joker", ante=state.ante), len(eligible))
    index, rng = state.rng.draw_weighted(
        stream_key("wheel_edition", ante=state.ante), [w for _, w in WHEEL_EDITIONS]
    )
    edition = WHEEL_EDITIONS[index][0]
    slot = eligible[pick]
    jokers = list(state.jokers)
    jokers[slot] = replace(jokers[slot], edition=edition)
    return replace(state, rng=rng, jokers=tuple(jokers))


def _judgement(state: RunState, store: ContentStore) -> RunState:
    """A random Joker by rarity weights (70 Common, 25 Uncommon, 5 Rare; never Legendary)."""
    from balatro import shop  # deferred: shop imports this module

    if not _joker_room(state):
        return state
    index, rng = state.rng.draw_weighted(
        stream_key("judgement_rarity", ante=state.ante), shop.rarity_weights(store)
    )
    state = replace(state, rng=rng)
    return _create_joker(state, store, (shop.RARITIES[index],), "judgement_joker")


def _wraith(state: RunState, store: ContentStore) -> RunState:
    """Money is set to $0 (debt too), then a Rare Joker is created if there is room. With every
    Rare owned (and no Showman) the plain Joker is created (wiki, Wraith)."""
    state = replace(state, money=0)
    return _create_joker(state, store, ("rare",), "wraith_joker")


def _the_soul(state: RunState, store: ContentStore) -> RunState:
    return _create_joker(state, store, ("legendary",), "soul_joker")


def _ankh(state: RunState, store: ContentStore) -> RunState:
    """Copy a random Joker, and destroy every other Joker that is not Eternal."""
    jokers = state.jokers
    if not jokers:
        return state
    pick, state = _draw(state, stream_key("ankh_copy", ante=state.ante), len(jokers))
    kept = [j for slot, j in enumerate(jokers) if slot == pick or _is_eternal(j)]
    return replace(state, jokers=tuple(kept) + (_copy_of(jokers[pick]),))


def _hex(state: RunState, store: ContentStore) -> RunState:
    """A random Joker with no edition gets Polychrome; every other non-Eternal Joker is
    destroyed."""
    eligible = _base_joker_slots(state)
    if not eligible:
        return state
    pick, state = _draw(state, stream_key("hex_recipient", ante=state.ante), len(eligible))
    recipient = eligible[pick]
    kept: list[JokerInstance] = []
    for slot, joker in enumerate(state.jokers):
        if slot == recipient:
            kept.append(replace(joker, edition="polychrome"))
        elif _is_eternal(joker):
            kept.append(joker)
    return replace(state, jokers=tuple(kept))


def _ectoplasm(state: RunState, store: ContentStore) -> RunState:
    """A random Joker with no edition becomes Negative. Hand size drops by one more on each use
    in the run (1, then 2, then 3, ...)."""
    eligible = _base_joker_slots(state)
    if not eligible:
        return state
    pick, state = _draw(state, stream_key("ectoplasm_joker", ante=state.ante), len(eligible))
    slot = eligible[pick]
    jokers = list(state.jokers)
    jokers[slot] = replace(jokers[slot], edition=NEGATIVE)
    drop = ECTOPLASM_FIRST_DROP + state.ectoplasm_uses
    rules = replace(state.rules, hand_size=state.rules.hand_size - drop)
    return replace(
        state, jokers=tuple(jokers), rules=rules, ectoplasm_uses=state.ectoplasm_uses + 1
    )


# --- dispatch -------------------------------------------------------------------------------

Effect = Callable[[RunState, ContentStore, tuple[int, ...]], RunState]


def _no_targets(fn: Callable[[RunState, ContentStore], RunState]) -> Effect:
    return lambda state, store, targets: fn(state, store)


def _effects() -> dict[str, Effect]:
    table: dict[str, Effect] = {
        "tarot.recreate_last_tarot_or_planet": _no_targets(_recreate_last),
        "tarot.create_planets": _no_targets(_create_planets),
        "tarot.create_tarots": _no_targets(_create_tarots),
        "tarot.double_money": _no_targets(_double_money),
        "tarot.jokers_sell_value_money": _no_targets(_jokers_sell_money),
        "tarot.increase_rank": lambda s, _st, t: _increase_rank(s, _st, t),
        "tarot.destroy_cards": lambda s, _st, t: _destroy(s, t),
        "tarot.convert_left_to_right": lambda s, _st, t: _death(s, t),
        "spectral.destroy_random_add_enhanced_faces": lambda s, st, _t: _destroy_random_add(
            s, st, _FACES, ENHANCED_FACE_COUNT
        ),
        "spectral.destroy_random_add_enhanced_aces": lambda s, st, _t: _destroy_random_add(
            s, st, _ACES, ENHANCED_ACE_COUNT
        ),
        "spectral.destroy_random_add_enhanced_numbers": lambda s, st, _t: _destroy_random_add(
            s, st, _NUMBERS, ENHANCED_NUMBER_COUNT
        ),
        "spectral.add_gold_seal": lambda s, _st, t: _gold_seal(s, t),
        "spectral.add_random_edition_to_card": lambda s, _st, t: _random_edition(s, t),
        "spectral.convert_hand_to_one_suit": _no_targets(_sigil),
        "spectral.convert_hand_to_one_rank": _no_targets(_ouija),
        "spectral.destroy_five_random_gain_20": _no_targets(_immolate),
        "spectral.copy_selected_card": lambda s, _st, t: _copy_selected(s, t),
        "spectral.upgrade_all_hands_one_level": _no_targets(black_hole),
        "tarot.random_joker_edition": _no_targets(_wheel_of_fortune),
        "tarot.create_joker": _no_targets(_judgement),
        "spectral.create_rare_joker": _no_targets(_wraith),
        "spectral.create_legendary_joker": _no_targets(_the_soul),
        "spectral.copy_random_joker_destroy_others": _no_targets(_ankh),
        "spectral.add_polychrome_to_random_joker_destroy_others": _no_targets(_hex),
        "spectral.add_negative_to_random_joker": _no_targets(_ectoplasm),
    }
    for key, enhancement in ENHANCE_EFFECTS.items():
        table[key] = (lambda e: lambda s, _st, t: _enhance(s, t, e))(enhancement)
    for key, suit in SUIT_EFFECTS.items():
        table[key] = (lambda su: lambda s, _st, t: _convert_suit(s, t, su))(suit)
    for key, seal in SEAL_EFFECTS.items():
        table[f"spectral.{key}"] = (lambda se: lambda s, _st, t: _seal(s, t, se))(seal)
    return table


def apply_effect(
    state: RunState, store: ContentStore, item_id: str, targets: tuple[int, ...] = ()
) -> RunState:
    """Run a tarot or spectral effect. The item must already be out of its slot."""
    effect = effect_of(store, item_id)
    fn = _effects().get(effect)
    if fn is None:
        raise NotImplementedError(f"{item_id}: effect {effect!r} is not implemented")
    return fn(state, store, targets)


def applicable(
    state: RunState, store: ContentStore, item_id: str, targets: tuple[int, ...]
) -> bool:
    """Whether this item, with these hand targets, can be used now."""
    if not implemented(store, item_id):
        return False
    low, high = target_bounds(store, item_id)
    hand_size = len(state.round.hand) if state.round is not None else 0
    if len(targets) < low or len(targets) > high:
        return False
    if any(not 0 <= t < hand_size for t in targets) or len(set(targets)) != len(targets):
        return False
    effect = effect_of(store, item_id)
    if effect == "tarot.recreate_last_tarot_or_planet":
        return state.last_tarot_or_planet is not None and has_room(state)
    if effect.startswith("spectral.destroy_random_add"):
        return hand_size >= 1
    if effect == "spectral.destroy_five_random_gain_20":
        return hand_size >= DESTROY_FOR_CASH
    if effect in JOKER_ROOM_EFFECTS and not _joker_room(state):
        return False
    if effect in BASE_JOKER_EFFECTS and not _base_joker_slots(state):
        return False
    if effect == "spectral.copy_random_joker_destroy_others" and not state.jokers:
        return False
    if effect in {"spectral.convert_hand_to_one_suit", "spectral.convert_hand_to_one_rank"}:
        return hand_size >= 1
    return True


def target_options(
    state: RunState, store: ContentStore, item_id: str, hand_size: int
) -> list[tuple[int, ...]]:
    """Every legal hand selection for this item (a single empty tuple when it needs none)."""
    if not implemented(store, item_id):
        return []
    low, high = target_bounds(store, item_id)
    options: list[tuple[int, ...]] = []
    for size in range(low, high + 1):
        for selection in combinations(range(hand_size), size):
            if applicable(state, store, item_id, selection):
                options.append(selection)
    return options


def use_from_slot(
    state: RunState, store: ContentStore, slot: int, targets: tuple[int, ...]
) -> RunState:
    """Use the consumable in `slot`: it leaves the slot, then its effect applies."""
    item_id = state.consumables[slot]
    remaining = state.consumables[:slot] + state.consumables[slot + 1 :]
    bonus = consumable_bonuses(state)  # the used item's sell bonus leaves with it
    flags = consumable_negatives(state)
    gone = replace(
        state,
        consumables=remaining,
        consumable_sell_bonus=bonus[:slot] + bonus[slot + 1 :],
        consumable_negative=flags[:slot] + flags[slot + 1 :],
    )
    return use_item(gone, store, item_id, targets)


def use_item(
    state: RunState, store: ContentStore, item_id: str, targets: tuple[int, ...] = ()
) -> RunState:
    """Use a consumable that is already out of its slot (a slot use, or a pack pick)."""
    kind = kind_of(store, item_id)
    if kind is ConsumableKind.PLANET:
        return apply_planet(state, store, item_id)
    if kind is ConsumableKind.TAROT and item_id != "the_fool":
        state = replace(state, last_tarot_or_planet=item_id)
    return apply_effect(state, store, item_id, targets)
