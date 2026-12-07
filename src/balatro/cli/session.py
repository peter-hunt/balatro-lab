"""Session state and command plumbing for the CLI: the Session object, card text parsing,
and the shared guards."""
from __future__ import annotations

import functools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, TypeVar

from balatro.actions import (
    Action,
    BuyOffer,
    Discard,
    LeaveShop,
    MoveConsumable,
    MoveJoker,
    OpenPack,
    PickPackItem,
    PlayCards,
    Reroll,
    RerollBoss,
    SelectBlind,
    SellConsumable,
    SellJoker,
    SkipPack,
    UseConsumable,
)
from balatro.cards import Card
from balatro.content.registry import ContentStore
from balatro.enums import Rank, Suit
from balatro.state import RunState

MAX_SELECTION = 5


_RANK_BY_LABEL: dict[str, Rank] = {
    **{str(r.value): r for r in Rank if r.value <= 10},
    "J": Rank.JACK,
    "Q": Rank.QUEEN,
    "K": Rank.KING,
    "A": Rank.ACE,
    "T": Rank.TEN,
}


_SUIT_BY_LETTER: dict[str, Suit] = {
    "S": Suit.SPADES,
    "H": Suit.HEARTS,
    "C": Suit.CLUBS,
    "D": Suit.DIAMONDS,
}


_RANK_LABEL: dict[int, str] = {11: "J", 12: "Q", 13: "K", 14: "A"}


_SUIT_LETTER: dict[Suit, str] = {v: k for k, v in _SUIT_BY_LETTER.items()}


class CommandError(Exception):
    """A user-facing problem with a command. Shown as an error line, never a traceback."""


@dataclass(slots=True)
class Session:
    store: ContentStore
    state: RunState | None = None
    seed: int | None = None
    history: list[Action] = field(default_factory=list)
    profile_path: Path | None = None  # None: no profile (replay, sim, tests)
    # How the CLI orders the held cards: "rank", "suit" or "off" (keep the engine's order).
    # A display convenience only: the engine never sorts, so training runs see the unsorted hand.
    sort_mode: str = "rank"
    # `quickbuy on`: a bare number in the shop buys that slot. Off by default, since it spends.
    quick_buy: bool = False
    # The states before each action, newest last, for `undo` (a lab tool, not a game rule).
    undo_stack: list[RunState] = field(default_factory=list)


UNDO_LIMIT = 100


_KIND_WORDS: dict[str, str] = {
    **dict.fromkeys(("j", "joker", "jokers"), "joker"),
    **dict.fromkeys(("c", "con", "cons", "consumable", "consumables"), "consumable"),
}


def kind_word(word: str, verb: str, extra: Sequence[str] = ()) -> str:
    """A joker/consumable word as typed (j, joker, c, con, consumable...) as "joker" or
    "consumable". Words in `extra` (view's shop, pack, card, deck) pass through as they are."""
    w = word.lower()
    if w in extra:
        return w
    if w in _KIND_WORDS:
        return _KIND_WORDS[w]
    words = ["joker (j)", "consumable (c)", *extra]
    choices = f"{', '.join(words[:-1])} or {words[-1]}"
    raise CommandError(f"{verb} what? Expected {choices}, got {word!r}")


def card_label(card: Card) -> str:
    rank = _RANK_LABEL.get(card.rank.value, str(card.rank.value))
    return f"{rank}{_SUIT_LETTER[card.suit]}"


def parse_card(text: str) -> Card:
    """Parse a card like "AH", "10S" or "2c" (rank then suit letter, case-insensitive)."""
    t = text.strip().upper()
    rank = _RANK_BY_LABEL.get(t[:-1]) if len(t) >= 2 else None
    suit = _SUIT_BY_LETTER.get(t[-1:]) if t else None
    if rank is None or suit is None:
        raise CommandError(f"not a card: {text!r} (expected rank then suit, e.g. AH or 10S)")
    return Card(rank, suit)


def _positions(indices: Sequence[int]) -> list[str]:
    """Positions as the player types and sees them: counted from 1. The engine counts from 0."""
    return [str(i + 1) for i in indices]


def _index(value: int, what: str = "position") -> int:
    """A number the player typed (counted from 1) as the engine's 0-based index. Zero and
    negatives are errors, never Python's wrap-around indexing."""
    if value < 1:
        raise CommandError(f"{what} numbers count from 1, got {value}")
    return value - 1


def describe(action: Action) -> str:
    """The command text that would take this action."""
    match action:
        case PlayCards(indices):
            return " ".join(["play", *_positions(indices)])
        case Discard(indices):
            return " ".join(["discard", *_positions(indices)])
        case SelectBlind(skip=skip):
            return "skip" if skip else "select"
        case RerollBoss():
            return "reroll boss"
        case BuyOffer(slot):
            return f"buy {slot + 1}"
        case OpenPack(slot):
            return f"open {slot + 1}"
        case PickPackItem(choice, targets):
            return " ".join(["pick", str(choice + 1), *_positions(targets)])
        case SkipPack():
            return "skip"
        case Reroll():
            return "reroll"
        case LeaveShop():
            return "leave"
        case SellJoker(slot):
            return f"sell {slot + 1}"
        case SellConsumable(slot):
            return f"sell consumable {slot + 1}"
        case UseConsumable(slot, targets):
            return " ".join(["use", str(slot + 1), *_positions(targets)])
        case MoveJoker(src, dst):
            return f"move joker {src + 1} {dst + 1}"
        case MoveConsumable(src, dst):
            return f"move consumable {src + 1} {dst + 1}"
    raise TypeError(f"no description for {action!r}")


def _guard(fn: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """Turn CommandError into an error result so one bad command never ends the session."""

    @functools.wraps(fn)
    def wrapper(ctx: Session, **kwargs: Any) -> dict[str, Any]:
        try:
            return fn(ctx, **kwargs)
        except CommandError as exc:
            return {"type": "error", "message": str(exc)}

    return wrapper


def _text(*lines: str) -> dict[str, Any]:
    return {"type": "text", "lines": list(lines)}


def _require_run(ctx: Session) -> RunState:
    if ctx.state is None:
        raise CommandError("no run in progress. Start one with: new <seed>")
    return ctx.state


T = TypeVar("T")


def _collect(values: Sequence[T | None]) -> tuple[T, ...]:
    return tuple(v for v in values if v is not None)


def _word_matches(word: str, item_id: str, name: str) -> bool:
    """A word names a deck or stake by its id, or by the first word of its name (Red Deck: red)."""
    w = word.lower()
    return w == item_id or w == name.lower().split()[0]


def _resolve_run_options(store: ContentStore, words: Sequence[str]) -> tuple[str | None, str]:
    """Read the deck and stake words of `new`. Returns (deck id or None, stake id).

    The order is fixed: the deck comes first, then the stake. `new 42 red white` is Red Deck on
    White Stake, and `new 42 - gold` is the base deck on Gold Stake. Bare words fill the deck
    slot, then the stake slot, and each must be a name of that kind. A word that is both a deck
    and a stake name (red, black, blue) is only a deck when it is first. `stake:black` and
    `deck:black` name a kind explicitly, in any position, and then the bare words fill the
    slot that is left.
    """
    deck: str | None = None
    stake: str | None = None
    deck_set = stake_set = False
    bare: list[str] = []
    for word in words:
        if word.startswith("stake:"):
            stake, stake_set = _lookup_stake(store, word[len("stake:") :]), True
        elif word.startswith("deck:"):
            deck, deck_set = _lookup_deck(store, word[len("deck:") :]), True
        else:
            bare.append(word)
    slots = [kind for kind, taken in (("deck", deck_set), ("stake", stake_set)) if not taken]
    if len(bare) > len(slots):
        raise CommandError(
            f"too many words: {' '.join(bare)!r}. The form is: new <seed> <deck> <stake>"
        )
    for slot, word in zip(slots, bare, strict=False):
        if slot == "deck":
            if word == "-":
                deck = None
            else:
                deck = next(
                    (d.id for d in store.decks.values() if _word_matches(word, d.id, d.name)),
                    None,
                )
                if deck is None:
                    raise CommandError(
                        f"{word!r} is not a deck, and the deck comes first. Decks: decks. "
                        f"For no deck use '-', or write stake:{word} to name a stake."
                    )
        else:
            stake = next(
                (s.id for s in store.stakes.values() if _word_matches(word, s.id, s.name)), None
            )
            if stake is None:
                raise CommandError(f"{word!r} is not a stake. Stakes: stakes.")
    return deck, stake or "white"


def _lookup_deck(store: ContentStore, word: str) -> str:
    for d in store.decks.values():
        if _word_matches(word, d.id, d.name):
            return d.id
    raise CommandError(f"unknown deck {word!r}. List them with: difficulty")


def _lookup_stake(store: ContentStore, word: str) -> str:
    for s in store.stakes.values():
        if _word_matches(word, s.id, s.name):
            return s.id
    raise CommandError(f"unknown stake {word!r}. List them with: difficulty")


def _hand_targets(values: Sequence[int | None]) -> tuple[int, ...]:
    """Hand positions typed by the player, counted from 1, as the 0-based indices of the engine."""
    return tuple(_index(v, "hand position") for v in _collect(values))


def _hand_indices(
    ctx: Session, values: Sequence[int | None], *, ordered: bool = False
) -> tuple[int, ...]:
    """Hand positions as 0-based indices. `ordered` keeps the order typed (a play's cards trigger
    in that order); otherwise they are sorted (a discard has no order)."""
    indices = _hand_targets(values)
    if not indices:
        raise CommandError("give at least one hand position")
    if len(indices) > MAX_SELECTION:
        raise CommandError(f"at most {MAX_SELECTION} cards")
    if len(set(indices)) != len(indices):
        raise CommandError("a position was given twice")
    round_ = _require_run(ctx).round
    if round_ is None:
        raise CommandError("Cards are played and discarded during a blind")
    hand_size = len(round_.hand)
    for i in indices:
        if not 0 <= i < hand_size:
            raise CommandError(f"no card at hand position {i + 1} (the hand has {hand_size})")
    return indices if ordered else tuple(sorted(indices))


SORT_MODES = ("rank", "suit", "off")
_SUIT_ORDER = {Suit.SPADES: 0, Suit.HEARTS: 1, Suit.CLUBS: 2, Suit.DIAMONDS: 3}


def _sort_key(card: Card, mode: str) -> tuple[int, ...]:
    """Rank mode: high to low, Stone cards last, ties by suit. Suit mode: by suit, then rank."""
    rank = 0 if card.is_stone() else -card.rank.value
    suit = _SUIT_ORDER[card.suit]
    return (int(card.is_stone()), rank, suit) if mode == "rank" else (suit, rank)


def sort_hand(state: RunState, mode: str) -> RunState:
    """The state with the held cards (and an open pack's hand) in the CLI's order. Mode "off"
    leaves the engine's order. The sort is stable, so equal cards keep their order."""
    if mode == "off":
        return state
    if state.round is not None:
        hand = tuple(sorted(state.round.hand, key=lambda c: _sort_key(c, mode)))
        state = replace(state, round=replace(state.round, hand=hand))
    if state.pack is not None and state.pack.hand:
        pack_hand = tuple(sorted(state.pack.hand, key=lambda c: _sort_key(c, mode)))
        state = replace(state, pack=replace(state.pack, hand=pack_hand))
    return state
