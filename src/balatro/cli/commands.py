"""The REPL command handlers. Each takes a Session and returns a result dict with a "type" key."""
from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Sequence
from typing import Any

from balatro import bosses, shop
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
from balatro.cli.render import (
    _SUIT_KEY,
    _SUIT_SYMBOL,
    _joker_row,
    _state_text,
    _step_lines,
    summarize,
)
from balatro.cli.session import (
    _RANK_LABEL,
    MAX_SELECTION,
    CommandError,
    Session,
    _collect,
    _guard,
    _hand_indices,
    _hand_targets,
    _require_run,
    _resolve_run_options,
    _text,
    describe,
    parse_card,
)
from balatro.content.registry import ContentStore
from balatro.engine import initial_hand_levels, legal_actions, new_run, step
from balatro.enums import Phase, Suit
from balatro.hands import evaluate
from balatro.jokers import is_debuffed
from balatro.preview import preview_points
from balatro.state import RunState


def _apply(ctx: Session, action: Action) -> dict[str, Any]:
    """Run one action through the engine and record it. Illegal moves become CommandErrors."""
    state = _require_run(ctx)
    try:
        result = step(state, ctx.store, action)
    except ValueError:
        raise CommandError(f"not legal now: {describe(action)}") from None
    except NotImplementedError as exc:
        raise CommandError(str(exc) or "not implemented in the engine yet") from None
    ctx.state = result.state
    ctx.history.append(action)
    played: tuple[Card, ...] = ()
    if isinstance(action, PlayCards) and state.round is not None:
        played = tuple(state.round.hand[i] for i in action.indices)
    return _step_lines(action, result.state, result.info, played, ctx.store)


@_guard
def cmd_new(
    ctx: Session, seed: int | None = None, a: str | None = None, b: str | None = None
) -> dict[str, Any]:
    """Start a new run. Seed (a random one if omitted), then deck, then stake. Replaces the run."""
    if seed is None:
        seed = random.SystemRandom().randrange(1, 10**9)
    deck, stake = _resolve_run_options(ctx.store, _collect((a, b)))
    ctx.state = new_run(seed, ctx.store, deck=deck, stake=stake)
    ctx.seed = seed
    ctx.history.clear()
    deck_label = "base rules" if deck is None else ctx.store.decks[deck].name
    stake_name = ctx.store.stakes[stake].name
    lines = [f"new run, seed {seed}, {deck_label}, {stake_name}"]
    return _text(*lines, *_state_text(ctx.state, ctx.store))


@_guard
def cmd_stakes(ctx: Session) -> dict[str, Any]:
    """List the stakes in game order: id, name, and what each one adds."""
    lines: list[str] = []
    for s in sorted(ctx.store.stakes.values(), key=lambda s: s.level):
        lines.append(f"{s.id:<8} {s.name:<14} {s.description}")
    return _text(*lines)


@_guard
def cmd_decks(ctx: Session) -> dict[str, Any]:
    """List the decks: id, name, effect text, and how to unlock each one."""
    lines: list[str] = []
    for deck in ctx.store.decks.values():
        lines.append(f"{deck.id:<10} {deck.name:<15} {deck.text}")
        lines.append(f"{'':<10} {'':<15} unlock: {deck.unlock}")
    return _text(*lines)


@_guard
def cmd_legal(ctx: Session, scope: str | None = None) -> dict[str, Any]:
    """List the legal actions now, numbered for `do <n>`. Card plays and discards are summarized
    (there are too many combinations to print); `legal all` lists every one."""
    if scope not in (None, "all"):
        raise CommandError(f"legal takes no argument or 'all', got {scope!r}")
    actions = legal_actions(_require_run(ctx), ctx.store)
    if not actions:
        return _text("no legal actions (the run is over)")
    card_actions = [i for i, a in enumerate(actions) if isinstance(a, (PlayCards, Discard))]
    if scope == "all":
        return _text(*(f"{i:>4}  {describe(a)}" for i, a in enumerate(actions)))
    lines = [f"{i:>4}  {describe(a)}" for i, a in enumerate(actions) if i not in card_actions]
    if card_actions:
        lines.append(
            f"      card plays and discards: {len(card_actions)} combinations. "
            "Type play or discard with positions, or 'legal all' to list them."
        )
    return _text(*lines)


@_guard
def cmd_do(ctx: Session, n: int) -> dict[str, Any]:
    """Take the legal action numbered n in the last `legal` list."""
    actions = legal_actions(_require_run(ctx), ctx.store)
    if not 0 <= n < len(actions):
        raise CommandError(f"no legal action {n} (there are {len(actions)})")
    return _apply(ctx, actions[n])


@_guard
def cmd_play(
    ctx: Session,
    c1: int,
    c2: int | None = None,
    c3: int | None = None,
    c4: int | None = None,
    c5: int | None = None,
) -> dict[str, Any]:
    """Play the cards at these hand positions (counted from 1)."""
    return _apply(ctx, PlayCards(_hand_indices(ctx, (c1, c2, c3, c4, c5))))


@_guard
def cmd_discard(
    ctx: Session,
    c1: int,
    c2: int | None = None,
    c3: int | None = None,
    c4: int | None = None,
    c5: int | None = None,
) -> dict[str, Any]:
    """Discard the cards at these hand positions (counted from 1)."""
    return _apply(ctx, Discard(_hand_indices(ctx, (c1, c2, c3, c4, c5))))


@_guard
def cmd_select(ctx: Session) -> dict[str, Any]:
    """Play the upcoming blind."""
    return _apply(ctx, SelectBlind())


@_guard
def cmd_skip_blind(ctx: Session) -> dict[str, Any]:
    """Skip the upcoming small or big blind for its tag."""
    return _apply(ctx, SelectBlind(skip=True))


@_guard
def cmd_reroll_boss(ctx: Session) -> dict[str, Any]:
    """Reroll the upcoming boss blind (Director's Cut or Retcon, $10)."""
    return _apply(ctx, RerollBoss())


@_guard
def cmd_buy(ctx: Session, slot: int) -> dict[str, Any]:
    """Buy or open the shop offer in this slot."""
    state = _require_run(ctx)
    if state.shop is not None and 0 <= slot < len(state.shop.offers):
        offer = state.shop.offers[slot]
        if offer is not None and offer.kind == "pack":
            return _apply(ctx, OpenPack(slot))
    return _apply(ctx, BuyOffer(slot))


@_guard
def cmd_open(ctx: Session, slot: int) -> dict[str, Any]:
    """Open the booster pack in this shop slot."""
    return _apply(ctx, OpenPack(slot))


@_guard
def cmd_sell(ctx: Session, slot: int, kind: str | None = None) -> dict[str, Any]:
    """Sell a joker (the default) or a consumable: `sell 2`, `sell joker 2`, `sell consumable 1`.
    The sell price is shown by `inspect joker <slot>`."""
    if kind is None or kind == "joker":
        return _apply(ctx, SellJoker(slot))
    if kind == "consumable":
        return _apply(ctx, SellConsumable(slot))
    raise CommandError(f"sell what? expected joker or consumable, got {kind!r}")


@_guard
def cmd_sell_consumable(ctx: Session, slot: int) -> dict[str, Any]:
    """Sell the consumable in this slot. Same as `sell consumable <slot>`, kept for old scripts."""
    return _apply(ctx, SellConsumable(slot))


@_guard
def cmd_reroll(ctx: Session) -> dict[str, Any]:
    """Reroll the random card slots in the shop, or the boss before a boss blind."""
    state = _require_run(ctx)
    if state.pack is None and state.phase is Phase.BLIND_SELECT:
        return _apply(ctx, RerollBoss())
    return _apply(ctx, Reroll())


@_guard
def cmd_leave(ctx: Session) -> dict[str, Any]:
    """Leave the shop and go to the next blind."""
    return _apply(ctx, LeaveShop())


@_guard
def cmd_pick(
    ctx: Session,
    choice: int,
    t1: int | None = None,
    t2: int | None = None,
    t3: int | None = None,
    t4: int | None = None,
    t5: int | None = None,
) -> dict[str, Any]:
    """Take item `choice` from the open pack, with its targets if it needs any."""
    return _apply(ctx, PickPackItem(choice, _hand_targets((t1, t2, t3, t4, t5))))


@_guard
def cmd_skip(ctx: Session) -> dict[str, Any]:
    """Leave the open booster pack, or skip the upcoming small or big blind for its tag."""
    state = _require_run(ctx)
    if state.pack is None and state.phase is Phase.BLIND_SELECT:
        return _apply(ctx, SelectBlind(skip=True))
    return _apply(ctx, SkipPack())


@_guard
def cmd_use(
    ctx: Session,
    slot: int,
    t1: int | None = None,
    t2: int | None = None,
    t3: int | None = None,
    t4: int | None = None,
    t5: int | None = None,
) -> dict[str, Any]:
    """Use the consumable in this slot, with targets if it needs any."""
    return _apply(ctx, UseConsumable(slot, _hand_targets((t1, t2, t3, t4, t5))))


@_guard
def cmd_move(ctx: Session, kind: str, src: int, dst: int) -> dict[str, Any]:
    """Move a joker or consumable from position src to position dst (remove, then insert)."""
    if kind == "joker":
        return _apply(ctx, MoveJoker(src, dst))
    if kind == "consumable":
        return _apply(ctx, MoveConsumable(src, dst))
    raise CommandError(f"move what? expected joker or consumable, got {kind!r}")


@_guard
def cmd_state(ctx: Session, fmt: str | None = None) -> dict[str, Any]:
    """Show the run. `state json` prints the same data as JSON."""
    state = _require_run(ctx)
    if fmt is None:
        return _text(*_state_text(state, ctx.store))
    if fmt == "json":
        return _text(json.dumps(summarize(state), indent=2))
    raise CommandError(f"state format must be json, got {fmt!r}")


def _card_text(card: Card, store: ContentStore) -> str:
    """A card in the deck list: its rank (or Stone), then its enhancement, edition and seal."""
    core = "Stone" if card.is_stone() else _RANK_LABEL.get(card.rank.value, str(card.rank.value))
    mods: list[str] = []
    if card.enhancement is not None and not card.is_stone():
        mods.append(store.enhancements[card.enhancement].name)
    if card.edition is not None:
        mods.append(store.editions[card.edition].name)
    if card.seal is not None:
        mods.append(store.seals[card.seal].name)
    return core + (f"[{', '.join(mods)}]" if mods else "")


@_guard
def cmd_deck(ctx: Session) -> dict[str, Any]:
    """The cards still in the deck this blind, by suit, each with its enhancement, edition and
    seal. Sorted by rank; the game does not show the draw order, so neither does this."""
    state = _require_run(ctx)
    if state.round is None:
        raise CommandError("the deck is shown during a blind")
    cards = state.round.deck.cards
    return _text(f"Deck: {len(cards)} cards left", *_suit_lines(cards, ctx.store))


def _suit_lines(cards: Sequence[Card], store: ContentStore) -> list[str]:
    """Cards grouped by suit, one line per suit with its count, sorted by rank within the suit."""
    lines: list[str] = []
    for suit in Suit:
        in_suit = sorted(
            (c for c in cards if c.suit is suit),
            key=lambda c: (c.is_stone(), 0 if c.is_stone() else c.rank.value, _card_text(c, store)),
        )
        if not in_suit:
            continue
        key = _SUIT_KEY[suit]
        labels = " ".join(_card_text(c, store) for c in in_suit)
        lines.append(f"  <{key}>{_SUIT_SYMBOL[suit]}</{key}> x{len(in_suit)}: {labels}")
    return lines


@_guard
def cmd_joker(ctx: Session) -> dict[str, Any]:
    """List the jokers you hold: position, name, rarity, edition and stickers, then the text.
    `inspect joker <slot>` shows one in detail."""
    jokers = _require_run(ctx).jokers
    if not jokers:
        return _text("no jokers")
    lines: list[str] = []
    for i, joker in enumerate(jokers):
        lines.append(_joker_row(i, joker, ctx.store))
        lines.append(f"    {ctx.store.jokers[joker.id].text}")
    return _text(*lines)


@_guard
def cmd_inspect(ctx: Session, what: str, slot: int | None = None) -> dict[str, Any]:
    """Detailed view. `inspect joker <slot>`: one joker's price, edition, sell price and state,
    with its full text. `inspect deck`: every playing card in the run, by suit, and where they are
    during a blind."""
    if what == "joker":
        if slot is None:
            raise CommandError("inspect joker needs a slot, e.g. inspect joker 0")
        return _text(*_joker_detail(_require_run(ctx), slot, ctx.store))
    if what == "deck":
        return _text(*_deck_detail(_require_run(ctx), ctx.store))
    raise CommandError(f"inspect what? expected joker or deck, got {what!r}")


def _joker_detail(state: RunState, slot: int, store: ContentStore) -> list[str]:
    if not 0 <= slot < len(state.jokers):
        raise CommandError(f"no joker in slot {slot} (the jokers are numbered from 0)")
    joker = state.jokers[slot]
    d = store.jokers[joker.id]
    lines = [f"{slot}: {d.name}  <{d.rarity}>{d.rarity}</{d.rarity}>"]
    lines.append(f"  id: {joker.id}")
    edition = store.editions[joker.edition]
    edition_text = "none"
    if joker.edition != "base":
        edition_text = f"{edition.name} (+${edition.cost_joker or 0} price)"
    lines.append(f"  edition: {edition_text}")
    stickers = [store.stickers[sid].name for sid in joker.stickers]
    lines.append(f"  stickers: {', '.join(stickers) if stickers else 'none'}")
    if joker.counter:
        lines.append(f"  scaling counter: {joker.counter}")
    if "perishable" in joker.stickers:
        lines.append(f"  perish rounds: {joker.perish_rounds}")
    if is_debuffed(joker, store):
        lines.append("  debuffed: yes (its effect is off right now)")
    price = shop.sell_price(state, store, slot)
    lines.append(f"  shop price: ${price.list_price} before discounts, ${price.discounted} now")
    half_text = f"half of ${price.discounted} = ${price.half}"
    bonus_text = f" + sell bonus ${price.bonus}" if price.bonus else ""
    lines.append(f"  sell now: ${price.total} ({half_text}{bonus_text})")
    if "eternal" in joker.stickers:
        lines.append("  sell: not allowed (Eternal)")
    lines.append(f"  text: {d.text}")
    return lines


def _deck_detail(state: RunState, store: ContentStore) -> list[str]:
    cards = state.deck_cards
    lines = [f"Deck: {len(cards)} playing cards in the run"]
    r = state.round
    if r is not None:
        lines.append(
            f"  draw pile {len(r.deck.cards)}, hand {len(r.hand)}, discarded {len(r.discard_pile)}"
        )
    specials: Counter[str] = Counter()
    for card in cards:
        if card.enhancement is not None and not card.is_stone():
            specials[store.enhancements[card.enhancement].name] += 1
        if card.edition is not None:
            specials[store.editions[card.edition].name] += 1
        if card.seal is not None:
            specials[store.seals[card.seal].name] += 1
    if specials:
        lines.append("  modified: " + ", ".join(f"{n} {name}" for name, n in specials.items()))
    lines += _suit_lines(cards, store)
    return lines


@_guard
def cmd_score(
    ctx: Session,
    c1: str,
    c2: str | None = None,
    c3: str | None = None,
    c4: str | None = None,
    c5: str | None = None,
) -> dict[str, Any]:
    """Score a hand on its own, e.g. score AH KH QH JH 10H: the hand type and a preview total from
    the hand's level and its scoring cards. Jokers and random effects are not counted, and there
    is no step-by-step breakdown, so the result is the same every time. Uses the current run's
    levels and boss rules when there is one; otherwise base levels."""
    cards = [parse_card(t) for t in _collect((c1, c2, c3, c4, c5))]
    if len(cards) > MAX_SELECTION:
        raise CommandError(f"at most {MAX_SELECTION} cards")
    hand = evaluate(cards)
    state = ctx.state
    levels = state.hand_levels if state is not None else initial_hand_levels(ctx.store)
    if state is not None and bosses.void_play(state, hand.hand_type, len(cards)):
        points = 0  # the current boss forbids this hand
    else:
        points = preview_points(cards, hand, levels[hand.hand_type])
    return _text(
        f"{hand.hand_type.value}: {points} points",
        "  preview: the hand's level and scoring cards; jokers and random effects are not counted",
    )
