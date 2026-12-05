"""Session state and command plumbing for the CLI: the Session object, card text parsing,
and the shared guards."""
from __future__ import annotations

import functools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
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
    """Hand positions as the player types and sees them: counted from 1."""
    return [str(i + 1) for i in indices]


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
            return f"buy {slot}"
        case OpenPack(slot):
            return f"open {slot}"
        case PickPackItem(choice, targets):
            return " ".join(["pick", str(choice), *_positions(targets)])
        case SkipPack():
            return "skip"
        case Reroll():
            return "reroll"
        case LeaveShop():
            return "leave"
        case SellJoker(slot):
            return f"sell {slot}"
        case SellConsumable(slot):
            return f"sell consumable {slot}"
        case UseConsumable(slot, targets):
            return " ".join(["use", str(slot), *_positions(targets)])
        case MoveJoker(src, dst):
            return f"move joker {src} {dst}"
        case MoveConsumable(src, dst):
            return f"move consumable {src} {dst}"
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
    raise CommandError(f"unknown deck {word!r}. List them with: decks")


def _lookup_stake(store: ContentStore, word: str) -> str:
    for s in store.stakes.values():
        if _word_matches(word, s.id, s.name):
            return s.id
    raise CommandError(f"unknown stake {word!r}. List them with: stakes")


def _hand_targets(values: Sequence[int | None]) -> tuple[int, ...]:
    """Hand positions typed by the player, counted from 1, as the 0-based indices of the engine."""
    return tuple(v - 1 for v in _collect(values))


def _hand_indices(ctx: Session, values: Sequence[int | None]) -> tuple[int, ...]:
    indices = _hand_targets(values)
    if not indices:
        raise CommandError("give at least one hand position")
    if len(indices) > MAX_SELECTION:
        raise CommandError(f"at most {MAX_SELECTION} cards")
    if len(set(indices)) != len(indices):
        raise CommandError("a position was given twice")
    round_ = _require_run(ctx).round
    hand_size = len(round_.hand) if round_ is not None else 0
    for i in indices:
        if not 0 <= i < hand_size:
            raise CommandError(f"no card at hand position {i + 1} (the hand has {hand_size})")
    return tuple(sorted(indices))
