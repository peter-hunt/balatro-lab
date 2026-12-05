"""Decks: the starting setup for a run, from data/decks.yaml.

A deck changes four things, and each has its own function here:
  - the rules: hands, discards, hand size, slots, money, and the Plasma and Green modifiers
    (apply_deck_rules, run once when the run starts);
  - the starting items: consumables and vouchers (apply_deck_rules checks the slot counts);
  - the cards: the deck's composition, built once per run (build_deck_cards);
  - the round-end payout rates (hand and discard money, interest) in economy.py.

Deck effects that need a feature not built yet (Ghost's spectrals in the shop, Anaglyph's
tags) are listed in data but not in IMPLEMENTED_EFFECTS. The loader warns about them.
"""
from __future__ import annotations

from dataclasses import replace

from balatro import tags
from balatro.cards import Card, Deck
from balatro.content.registry import ContentStore
from balatro.content.schema import DeckDef
from balatro.enums import Rank, Suit
from balatro.rng import RngState, stream_key
from balatro.state import RunRules, RunState

# deck.ghost_spectrals: shop._card_weights adds Spectral cards to the random slots for deck "ghost".
# deck.anaglyph_tags: boss_defeated gives a Double Tag after each Boss Blind.
IMPLEMENTED_EFFECTS = frozenset(
    {
        "deck.no_face_cards",
        "deck.checkered_suits",
        "deck.random_cards",
        "deck.ghost_spectrals",
        "deck.anaglyph_tags",
    }
)

ANAGLYPH_TAG = "double_tag"  # tags.yaml id of the Double Tag Anaglyph gives

_FACE_RANKS = frozenset({Rank.JACK, Rank.QUEEN, Rank.KING})
_CHECKERED_SUITS = {
    Suit.CLUBS: Suit.SPADES,
    Suit.DIAMONDS: Suit.HEARTS,
    Suit.SPADES: Suit.SPADES,
    Suit.HEARTS: Suit.HEARTS,
}


def _or_base(value: int | None, base: int) -> int:
    return base if value is None else value


def boss_defeated(state: RunState, store: ContentStore) -> RunState:
    """Anaglyph: a Double Tag after each Boss Blind is won. It is held like any tag, so the next
    tag gained is copied by it (tags.gain_tag)."""
    if state.deck_id != "anaglyph":
        return state
    return tags.gain_tag(state, store, ANAGLYPH_TAG)


def apply_deck_rules(base: RunRules, deck: DeckDef) -> RunRules:
    """The run's rules after this deck's changes. Raises ValueError if the result is impossible."""
    rules = replace(
        base,
        hands_per_round=base.hands_per_round + deck.hands_delta,
        discards_per_round=base.discards_per_round + deck.discards_delta,
        hand_size=base.hand_size + deck.hand_size_delta,
        joker_slots=base.joker_slots + deck.joker_slots_delta,
        consumable_slots=base.consumable_slots + deck.consumable_slots_delta,
        starting_money=base.starting_money + deck.money_delta,
        balance_chips_mult=deck.balance_chips_mult,
        blind_size_mult=deck.blind_size_mult,
        hand_end_money=_or_base(deck.hand_end_money, base.hand_end_money),
        discard_end_money=_or_base(deck.discard_end_money, base.discard_end_money),
        earns_interest=deck.earns_interest,
    )
    if rules.hands_per_round < 1:
        raise ValueError(f"deck {deck.id!r} leaves no hands per round")
    if rules.joker_slots < 0 or rules.consumable_slots < 0 or rules.hand_size < 1:
        raise ValueError(f"deck {deck.id!r} leaves a negative slot count or hand size")
    if rules.blind_size_mult <= 0:
        raise ValueError(f"deck {deck.id!r}: blind_size_mult must be positive")
    if len(deck.starting_consumables) > rules.consumable_slots:
        raise ValueError(
            f"deck {deck.id!r} starts with {len(deck.starting_consumables)} consumables "
            f"but has {rules.consumable_slots} slots"
        )
    return rules


def build_deck_cards(deck: DeckDef, rng: RngState) -> tuple[tuple[Card, ...], RngState]:
    """The run's full card list before any shuffle. Returns the new RNG state too, because
    Erratic draws ranks and suits from its own stream."""
    cards = Deck.standard().cards
    if deck.effect == "deck.no_face_cards":
        cards = tuple(c for c in cards if c.rank not in _FACE_RANKS)
    elif deck.effect == "deck.checkered_suits":
        cards = tuple(replace(c, suit=_CHECKERED_SUITS[c.suit]) for c in cards)
    elif deck.effect == "deck.random_cards":
        ranks, suits = list(Rank), list(Suit)
        key = stream_key("deck_build")
        randomized = []
        for _ in cards:
            r, rng = rng.draw_index(key, len(ranks))
            s, rng = rng.draw_index(key, len(suits))
            randomized.append(Card(ranks[r], suits[s]))
        cards = tuple(randomized)
    return cards, rng
