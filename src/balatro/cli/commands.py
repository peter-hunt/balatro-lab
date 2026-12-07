"""The REPL command handlers. Each takes a Session and returns a result dict with a "type" key."""
from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Sequence
from typing import Any

from balatro import bosses, shop, unlocks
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
from balatro.cli import profile_store
from balatro.cli.explain import run_over, why_illegal
from balatro.cli.render import (
    _SUIT_KEY,
    _SUIT_SYMBOL,
    _card_markup,
    _consumable_kind,
    _consumable_name,
    _hand_lines,
    _heading,
    _idx,
    _item_name,
    _item_text,
    _joker_row,
    _kind_tag,
    _modifier_names,
    _state_text,
    _step_lines,
    consumable_lines,
    hands_lines,
    joker_text,
    summarize,
    target_hint,
)
from balatro.cli.session import (
    _RANK_LABEL,
    MAX_SELECTION,
    SORT_MODES,
    UNDO_LIMIT,
    CommandError,
    Session,
    _collect,
    _guard,
    _hand_indices,
    _hand_targets,
    _index,
    _require_run,
    _resolve_run_options,
    _text,
    describe,
    kind_word,
    parse_card,
    sort_hand,
)
from balatro.content.registry import ContentStore
from balatro.engine import initial_hand_levels, legal_actions, new_run, step
from balatro.enums import Phase, Suit
from balatro.hands import evaluate
from balatro.jokers import is_debuffed
from balatro.preview import preview_points
from balatro.shop import offer_price
from balatro.state import RunState

_PACK_ACTIONS = (PickPackItem, SkipPack)


def _apply(ctx: Session, action: Action) -> dict[str, Any]:
    """Run one action through the engine and record it. Illegal moves become CommandErrors."""
    state = _require_run(ctx)
    over = run_over(state)
    if over:
        raise CommandError(over)
    if state.pack is not None and not isinstance(action, _PACK_ACTIONS):
        raise CommandError(
            "A booster pack is open: type a choice number (with its targets) to take it, or "
            "`skip` to leave it, before doing anything else"
        )
    try:
        result = step(state, ctx.store, action)
    except ValueError:
        raise CommandError(why_illegal(state, ctx.store, action)) from None
    except NotImplementedError as exc:
        raise CommandError(str(exc) or "Not implemented in the engine yet") from None
    ctx.undo_stack.append(state)
    del ctx.undo_stack[:-UNDO_LIMIT]
    ctx.state = sort_hand(result.state, ctx.sort_mode)
    ctx.history.append(action)
    if ctx.profile_path is not None:
        profile_store.save(ctx.profile_path, result.state)
    return _step_lines(action, state, ctx.state, result.info, ctx.store)


@_guard
def cmd_new(
    ctx: Session, seed: int | None = None, a: str | None = None, b: str | None = None
) -> dict[str, Any]:
    """Start a new run. Seed (a random one if omitted), then deck, then stake. Replaces the run."""
    if seed is None:
        seed = random.SystemRandom().randrange(1, 10**9)
    deck, stake = _resolve_run_options(ctx.store, _collect((a, b)))
    totals, unlocked = (
        profile_store.load(ctx.profile_path) if ctx.profile_path else ({}, frozenset())
    )
    ctx.state = new_run(
        seed, ctx.store, deck=deck, stake=stake, profile_totals=totals, profile_unlocked=unlocked
    )
    if ctx.profile_path is not None:
        profile_store.save(ctx.profile_path, ctx.state)
    ctx.seed = seed
    ctx.history.clear()
    ctx.undo_stack.clear()
    deck_label = "Base Rules" if deck is None else ctx.store.decks[deck].name
    stake_name = ctx.store.stakes[stake].name
    lines = [f"<ok>\u2713</ok> New run: seed {seed}, {deck_label}, {stake_name}.", ""]
    return _text(*lines, *_state_text(ctx.state, ctx.store))


@_guard
def cmd_difficulty(ctx: Session) -> dict[str, Any]:
    """The decks and stakes a run can start with, for `new [seed] [deck] [stake]`. Every deck
    and stake can be chosen (design.md, Q29); each stake adds its rule to every stake below it."""
    store = ctx.store
    decks = list(store.decks.values())
    stakes = sorted(store.stakes.values(), key=lambda s: s.level)
    width = max(len(d.id) for d in decks)
    lines = [f"{_heading('Decks')} <dim>start a run with</dim> <cmd>new 42 red</cmd>"]
    lines += [f"  <index>{d.id:<{width}}</index>  {d.text}" for d in decks]
    width = max(len(s.id) for s in stakes)
    lines += [
        "",
        f"{_heading('Stakes')} <dim>each adds to the ones above it:</dim> "
        "<cmd>new 42 red gold</cmd>",
    ]
    lines += [f"  <index>{s.id:<{width}}</index>  {s.description}" for s in stakes]
    return _text(*lines)


@_guard
def cmd_legal(ctx: Session, scope: str | None = None) -> dict[str, Any]:
    """List the legal actions now, numbered for `do <n>`. Card plays and discards are summarized
    (there are too many combinations to print); `legal all` lists every one."""
    if scope not in (None, "all"):
        raise CommandError(f"legal takes no argument or 'all', got {scope!r}")
    actions = legal_actions(_require_run(ctx), ctx.store)
    if not actions:
        return _text("<dim>No legal actions (the run is over).</dim>")
    card_actions = [i for i, a in enumerate(actions) if isinstance(a, (PlayCards, Discard))]
    if scope == "all":
        return _text(
            *(f"{_idx(i)}  <cmd>{describe(a)}</cmd>" for i, a in enumerate(actions, start=1))
        )
    lines = [
        f"{_idx(i)}  <cmd>{describe(a)}</cmd>"
        for i, a in enumerate(actions, start=1)
        if i - 1 not in card_actions
    ]
    if card_actions:
        lines.append(
            f"    <dim>Card plays and discards: {len(card_actions)} combinations. "
            "Type play or discard with positions, or 'legal all' to list them.</dim>"
        )
    return _text(*lines)


@_guard
def cmd_do(ctx: Session, n: int) -> dict[str, Any]:
    """Take the legal action numbered n in the last `legal` list (numbered from 1)."""
    actions = legal_actions(_require_run(ctx), ctx.store)
    index = _index(n, "action")
    if index >= len(actions):
        raise CommandError(f"no legal action {n} (there are {len(actions)})")
    return _apply(ctx, actions[index])


@_guard
def cmd_play(
    ctx: Session,
    c1: int,
    c2: int | None = None,
    c3: int | None = None,
    c4: int | None = None,
    c5: int | None = None,
) -> dict[str, Any]:
    """Play the cards at these hand positions (counted from 1). They score and trigger in the
    order typed: `play 3 1` scores card 3 first, which matters for retriggers and jokers."""
    return _apply(ctx, PlayCards(_hand_indices(ctx, (c1, c2, c3, c4, c5), ordered=True)))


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
def cmd_sort(ctx: Session, mode: str | None = None) -> dict[str, Any]:
    """Order the held cards: `sort rank` (high to low), `sort suit`, or `sort off` to keep the
    deal order (new cards then fill the slots of played cards). No argument shows the mode.
    The choice is kept for the session; the engine itself never sorts."""
    if mode is None:
        return _text(f"Sort: {ctx.sort_mode}. Change it with: sort rank | suit | off")
    if mode not in SORT_MODES:
        raise CommandError(f"Sort what? Expected rank, suit or off, got {mode!r}")
    ctx.sort_mode = mode
    if ctx.state is not None:
        ctx.state = sort_hand(ctx.state, mode)
    lines = [f"<ok>\u2713</ok> Sorting {'off' if mode == 'off' else 'by ' + mode}."]
    if ctx.state is not None and ctx.state.round is not None:
        lines.append(_hand_lines(ctx.state))
    return _text(*lines)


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
    """Buy or open the shop offer in this slot (counted from 1)."""
    state = _require_run(ctx)
    slot = _index(slot, "shop slot")
    if state.shop is not None and 0 <= slot < len(state.shop.offers):
        offer = state.shop.offers[slot]
        if offer is not None and offer.kind == "pack":
            return _apply(ctx, OpenPack(slot))
    return _apply(ctx, BuyOffer(slot))


@_guard
def cmd_open(ctx: Session, slot: int) -> dict[str, Any]:
    """Open the booster pack in this shop slot (counted from 1)."""
    return _apply(ctx, OpenPack(_index(slot, "shop slot")))


@_guard
def cmd_sell(ctx: Session, slot: int, kind: str | None = None) -> dict[str, Any]:
    """Sell a joker (the default) or a consumable: `sell 2`, `sell j 2`, `sell c 1`.
    Slots count from 1. The sell price is shown by `view joker <slot>`."""
    if kind is None or kind_word(kind, "Sell") == "joker":
        return _apply(ctx, SellJoker(_index(slot, "joker slot")))
    return _apply(ctx, SellConsumable(_index(slot, "consumable slot")))


@_guard
def cmd_sell_consumable(ctx: Session, slot: int) -> dict[str, Any]:
    """Sell the consumable in this slot. Same as `sell consumable <slot>`, kept for old scripts."""
    return _apply(ctx, SellConsumable(_index(slot, "consumable slot")))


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
    """Take item `choice` (counted from 1) from the open pack, with its targets if it needs any."""
    index = _index(choice, "pack choice")
    return _apply(ctx, PickPackItem(index, _hand_targets((t1, t2, t3, t4, t5))))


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
    """Use the consumable in this slot (counted from 1), with targets if it needs any."""
    index = _index(slot, "consumable slot")
    return _apply(ctx, UseConsumable(index, _hand_targets((t1, t2, t3, t4, t5))))


@_guard
def cmd_move(ctx: Session, kind: str, src: int, dst: int) -> dict[str, Any]:
    """Move a joker or consumable from slot src to dst, counted from 1 (remove, then insert):
    `move j 1 3`, `move c 2 1`."""
    kind = kind_word(kind, "Move")
    src_index, dst_index = _index(src, "slot"), _index(dst, "slot")
    if kind == "joker":
        return _apply(ctx, MoveJoker(src_index, dst_index))
    return _apply(ctx, MoveConsumable(src_index, dst_index))


@_guard
def cmd_state(ctx: Session, fmt: str | None = None) -> dict[str, Any]:
    """Show the run. `state json` prints the same data as JSON."""
    state = _require_run(ctx)
    if fmt is None:
        return _text(*_state_text(state, ctx.store))
    if fmt == "json":
        return _text(json.dumps(summarize(state), indent=2))
    raise CommandError(f"State format must be json, got {fmt!r}")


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
def cmd_deck(ctx: Session, scope: str | None = None) -> dict[str, Any]:
    """The playing cards, by suit, each with its enhancement, edition and seal. During a blind:
    the cards left to draw (`deck all`: the whole deck). Outside a blind: the whole deck.
    Sorted by rank; the game does not show the draw order, so neither does this."""
    if scope not in (None, "all"):
        raise CommandError(f"deck takes no argument or 'all', got {scope!r}")
    state = _require_run(ctx)
    if state.round is None or scope == "all":
        return _text(*_deck_detail(state, ctx.store))
    cards = state.round.deck.cards
    total = len(state.deck_cards)
    return _text(
        f"{_heading('Deck')} {len(cards)} left to draw of {total} "
        "<dim>(deck all: the whole deck)</dim>",
        *_suit_lines(cards, ctx.store),
    )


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
        lines.append(f"  <{key}>{_SUIT_SYMBOL[suit]} x{len(in_suit)}</{key}>  {labels}")
    return lines


@_guard
def cmd_joker(ctx: Session) -> dict[str, Any]:
    """List the jokers you hold: position, name, rarity, edition and stickers, then the text.
    `view joker <slot>` shows one in detail."""
    state = _require_run(ctx)
    jokers = state.jokers
    if not jokers:
        return _text("<dim>No jokers.</dim>")
    lines: list[str] = []
    for i, joker in enumerate(jokers, start=1):
        text = joker_text(joker, state, ctx.store)
        lines += [_joker_row(i, joker, ctx.store, state), f"      {text}", ""]
    return _text(*lines[:-1])


_VIEW_EXTRA = ("shop", "pack", "card", "deck")


@_guard
def cmd_consumables(ctx: Session) -> dict[str, Any]:
    """List the consumables you hold: slot, name, kind, the cards each needs, then its text.
    `view consumable <slot>` shows one in detail."""
    state = _require_run(ctx)
    lines = consumable_lines(state, ctx.store)
    if not lines:
        return _text("<dim>No consumables.</dim>")
    slots = state.rules.consumable_slots
    return _text(f"{_heading('Consumables')} {len(state.consumables)}/{slots}", *lines)


@_guard
def cmd_view(ctx: Session, what: str, slot: int | None = None) -> dict[str, Any]:
    """One thing in detail:
    `view joker <slot>` (or j): price, edition, sell price, state and full text.
    `view consumable <slot>` (or c): what it does and the cards it needs.
    `view shop <slot>`, `view pack <choice>`: one offer or pack choice.
    `view card <position>`: a card in your hand (or an open pack's cards).
    `view deck`: every playing card in the run, by suit (as `deck all`)."""
    state = _require_run(ctx)
    kind = kind_word(what, "View", _VIEW_EXTRA)
    if kind == "deck":
        return _text(*_deck_detail(state, ctx.store))
    if slot is None:
        raise CommandError(f"View {kind} needs a number, e.g. view {kind} 1")
    if kind == "joker":
        return _text(*_joker_detail(state, slot, ctx.store))
    if kind == "consumable":
        return _text(*_consumable_detail(state, slot, ctx.store))
    if kind == "shop":
        return _text(*_shop_detail(state, slot, ctx.store))
    if kind == "pack":
        return _text(*_pack_detail(state, slot, ctx.store))
    return _text(*_card_detail(state, slot, ctx.store))


def _consumable_detail(state: RunState, number: int, store: ContentStore) -> list[str]:
    if not 1 <= number <= len(state.consumables):
        raise CommandError(f"No consumable in slot {number} (you hold {len(state.consumables)})")
    item = state.consumables[number - 1]
    kind = _consumable_kind(item, store)
    lines = [f"{_idx(number)}  {_consumable_name(item, store)}  {_kind_tag(kind, item, store)}"]
    lines.append(f"  Text: {_item_text(kind, item, store) or '-'}")
    hint = target_hint(item, store)
    lines.append(f"  Targets: {hint + ' from your hand' if hint else 'none'}")
    lines.append(f"  Use: use {number}" + (" <positions>" if hint else ""))
    return lines


def _shop_detail(state: RunState, number: int, store: ContentStore) -> list[str]:
    offers = state.shop.offers if state.shop is not None else ()
    if not offers:
        raise CommandError("The shop is closed")
    if not 1 <= number <= len(offers):
        raise CommandError(f"No offer in slot {number} (the shop has {len(offers)})")
    offer = offers[number - 1]
    if offer is None:
        raise CommandError(f"Slot {number} is empty")
    name = _item_name(offer.kind, offer.item_id, store)
    lines = [f"{_idx(number)}  {name}  {_kind_tag(offer.kind, offer.item_id, store)}".rstrip()]
    lines.append(f"  Price: <money>${offer_price(state, offer, store)}</money>")
    if offer.kind == "joker":
        mods = _modifier_names(offer.edition, offer.stickers, store)
        lines.append(f"  Edition and stickers: {', '.join(mods) if mods else 'None'}")
    lines.append(f"  Text: {_item_text(offer.kind, offer.item_id, store) or '-'}")
    if offer.kind in ("tarot", "spectral"):
        hint = target_hint(offer.item_id, store)
        lines.append(f"  Targets: {hint + ' from your hand' if hint else 'none'}")
    return lines


def _pack_detail(state: RunState, number: int, store: ContentStore) -> list[str]:
    if state.pack is None:
        raise CommandError("No booster pack is open")
    choices = state.pack.choices
    if not 1 <= number <= len(choices):
        raise CommandError(f"No choice {number} in this pack (it has {len(choices)})")
    c = choices[number - 1]
    if c.kind == "playing_card" and c.card is not None:
        lines = [f"{_idx(number)}  {_card_markup(c.card)}  Playing Card"]
        lines += _card_mod_lines(c.card, store)
        return lines
    name = _item_name(c.kind, c.item_id, store)
    lines = [f"{_idx(number)}  {name}  {_kind_tag(c.kind, c.item_id, store)}"]
    if c.kind == "joker":
        mods = _modifier_names(c.edition, c.stickers, store)
        lines.append(f"  Edition and stickers: {', '.join(mods) if mods else 'None'}")
    lines.append(f"  Text: {_item_text(c.kind, c.item_id, store) or '-'}")
    if c.kind in ("tarot", "spectral"):
        hint = target_hint(c.item_id, store)
        lines.append(f"  Targets: {hint if hint else 'none'}")
        lines.append(f"  Take: {number}" + (" <positions>" if hint else ""))
    return lines


def _card_mod_lines(card: Card, store: ContentStore) -> list[str]:
    """One line for each of the card's enhancement, edition and seal, with what it does."""
    lines: list[str] = []
    if card.enhancement is not None:
        e = store.enhancements[card.enhancement]
        lines.append(f"  Enhancement: {e.name}. {e.text}")
    if card.edition is not None:
        d = store.editions[card.edition]
        lines.append(f"  Edition: {d.name}. {d.text}")
    if card.seal is not None:
        sl = store.seals[card.seal]
        lines.append(f"  Seal: {sl.name}. {sl.text}")
    if card.debuffed:
        lines.append("  Debuffed: yes (it scores nothing this blind)")
    return lines or ["  No enhancement, edition or seal"]


def _card_detail(state: RunState, number: int, store: ContentStore) -> list[str]:
    if state.round is not None:
        cards = state.round.hand
    elif state.pack is not None and state.pack.hand:
        cards = state.pack.hand
    else:
        raise CommandError("There are no cards in hand now")
    if not 1 <= number <= len(cards):
        raise CommandError(f"No card at hand position {number} (the hand has {len(cards)})")
    card = cards[number - 1]
    face = "Stone Card" if card.is_stone() else _card_markup(card)
    return [f"{_idx(number)}  {face}", *_card_mod_lines(card, store)]


def _joker_detail(state: RunState, number: int, store: ContentStore) -> list[str]:
    """One joker in detail. `number` is the slot as typed, counted from 1."""
    if not 1 <= number <= len(state.jokers):
        raise CommandError(f"No joker in slot {number} (you hold {len(state.jokers)})")
    slot = number - 1
    joker = state.jokers[slot]
    d = store.jokers[joker.id]
    lines = [f"{_idx(number)}  {d.name}  <{d.rarity}>{d.rarity.capitalize()}</{d.rarity}>"]
    lines.append(f"  {joker_text(joker, state, store)}")
    if joker.edition != "base":
        edition = store.editions[joker.edition]
        name = f"<{joker.edition}>{edition.name}</{joker.edition}>"
        lines.append(f"  Edition: {name} (+${edition.cost_joker or 0} price)")
    stickers = [store.stickers[sid].name for sid in joker.stickers]
    if stickers:
        lines.append(f"  Stickers: {', '.join(stickers)}")
    if joker.counter:
        lines.append(f"  Scaling counter: {joker.counter}")
    if "perishable" in joker.stickers:
        lines.append(f"  Perish rounds: {joker.perish_rounds}")
    if is_debuffed(joker, store):
        lines.append("  Debuffed: yes (its effect is off right now)")
    price = shop.sell_price(state, store, slot)
    listed = (
        f" (${price.list_price} before discounts)"
        if price.list_price != price.discounted
        else ""
    )
    lines.append(f"  Price: ${price.discounted}{listed}")
    if "eternal" in joker.stickers:
        lines.append("  Sell: not allowed (Eternal)")
    else:
        bonus = f" + ${price.bonus} sell bonus" if price.bonus else ""
        lines.append(f"  Sells for: <money>${price.total}</money> (half the price{bonus})")
    lines.append(f"  <dim>Id: {joker.id}</dim>")
    return lines


def _deck_detail(state: RunState, store: ContentStore) -> list[str]:
    cards = state.deck_cards
    lines = [f"{_heading('Deck')} {len(cards)} playing cards in the run"]
    r = state.round
    if r is not None:
        lines.append(
            f"  Draw pile {len(r.deck.cards)}, hand {len(r.hand)}, discarded {len(r.discard_pile)}"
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
        lines.append("  Modified: " + ", ".join(f"{n} {name}" for name, n in specials.items()))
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
    """Score a hand on its own, e.g. `score AH KH QH JH 10H`, or cards in your hand by position,
    e.g. `score 1 3 5` (nothing is played): the hand type and a preview total from
    the hand's level and its scoring cards. Jokers and random effects are not counted, and there
    is no step-by-step breakdown, so the result is the same every time. Uses the current run's
    levels and boss rules when there is one; otherwise base levels."""
    words = _collect((c1, c2, c3, c4, c5))
    if all(w.isdigit() for w in words):  # hand positions: a card always has a suit letter
        if ctx.state is None or ctx.state.round is None:
            raise CommandError("Positions need a blind in play; otherwise give cards: AH KH")
        held = ctx.state.round.hand
        cards = [held[i] for i in _hand_indices(ctx, [int(w) for w in words], ordered=True)]
    else:
        cards = [parse_card(t) for t in words]
    if len(cards) > MAX_SELECTION:
        raise CommandError(f"At most {MAX_SELECTION} cards")
    hand = evaluate(cards)
    state = ctx.state
    levels = state.hand_levels if state is not None else initial_hand_levels(ctx.store)
    if state is not None and bosses.void_play(state, hand.hand_type, len(cards)):
        points = 0  # the current boss forbids this hand
    else:
        points = preview_points(cards, hand, levels[hand.hand_type])
    return _text(
        f"<hand_type>{ctx.store.hands[hand.hand_type.value].name}</hand_type>: {points} points",
        "  <dim>Preview: the hand's level and scoring cards; jokers and random effects are not "
        "counted.</dim>",
    )


@_guard
def cmd_hands(ctx: Session) -> dict[str, Any]:
    """Level, chips and mult of every poker hand, and how often each was played this run.
    Secret hands (Five of a Kind, Flush House, Flush Five) show ??? until first played."""
    state = ctx.state
    levels = state.hand_levels if state is not None else initial_hand_levels(ctx.store)
    return _text(*hands_lines(state, ctx.store, levels))


@_guard
def cmd_unlocks(ctx: Session, what: str | None = None) -> dict[str, Any]:
    """Progress toward each upgraded voucher. `unlocks all` unlocks them all (for testing; saved to
    the profile when there is one). `unlocks reset` clears the saved profile."""
    state = _require_run(ctx)
    if what == "all":
        ctx.state = profile_store.unlock_all(ctx.profile_path, state, ctx.store)
        state = ctx.state
    elif what == "reset":
        if ctx.profile_path is not None:
            ctx.profile_path.unlink(missing_ok=True)
        return _text("<ok>\u2713</ok> Profile cleared. It takes effect from the next `new`.")
    elif what is not None:
        raise CommandError(f"unlocks takes no argument, 'all' or 'reset', got {what!r}")
    lines = [f"<dim>{'Voucher':<14} {'Progress':<14} {'Status':<13} Condition</dim>"]
    for vid in ctx.store.vouchers:
        v = ctx.store.vouchers[vid]
        if v.tier != "upgraded":
            continue
        own = "Owned" if vid in state.vouchers else (
            "Base owned" if v.upgrade_of in state.vouchers else "Base missing"
        )
        lines.append(f"{v.name:<14} {unlocks.progress(state, vid):<14} {own:<13} {v.unlock}")
    return _text(*lines)


@_guard
def cmd_undo(ctx: Session) -> dict[str, Any]:
    """Take back the last action (a lab tool for trying lines, not a game rule). Repeat to go
    further back. The same action replays the same way, since the run's randomness is seeded."""
    if not ctx.undo_stack:
        raise CommandError("Nothing to undo")
    ctx.state = sort_hand(ctx.undo_stack.pop(), ctx.sort_mode)
    undone = ctx.history.pop() if ctx.history else None
    what = f": {describe(undone)}" if undone is not None else ""
    done = f"<ok>\u2713</ok> Undid the last action{what}."
    return _text(done, "", *_state_text(ctx.state, ctx.store))


@_guard
def cmd_quickbuy(ctx: Session, mode: str | None = None) -> dict[str, Any]:
    """`quickbuy on`: in the shop, a bare number buys that slot (`3` is `buy 3`). Off by default,
    since it spends money. No argument shows the setting."""
    if mode is None:
        setting = "on" if ctx.quick_buy else "off"
        return _text(f"Quick buy: {setting}. Change it with: quickbuy on | off")
    if mode not in ("on", "off"):
        raise CommandError(f"Quickbuy takes on or off, got {mode!r}")
    ctx.quick_buy = mode == "on"
    return _text(f"<ok>\u2713</ok> Quick buy {mode}.")
