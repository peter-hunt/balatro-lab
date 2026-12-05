"""Turn command results and the run into text: state, blinds, jokers, scores and cash-out lines."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from balatro import blinds, screens, tags
from balatro.actions import (
    Action,
    Discard,
    PlayCards,
    RerollBoss,
    SelectBlind,
)
from balatro.cards import Card
from balatro.cli.session import _RANK_LABEL, _text, card_label, describe
from balatro.content.registry import ContentStore
from balatro.display import style
from balatro.economy import RED_STAKE_LEVEL
from balatro.enums import BlindKind, Phase, Suit
from balatro.jokers import (
    Effect,
    JokerInstance,
    is_debuffed,
    joker_slots_total,
    joker_slots_used,
)
from balatro.scoring import ScoreStep
from balatro.shop import offer_price
from balatro.state import RunState


def summarize(state: RunState) -> dict[str, Any]:
    """Plain-data view of a run. `state --json` prints it; the text view is built from it."""
    out: dict[str, Any] = {
        "phase": state.phase.value,
        "ante": state.ante,
        "round": state.round_number,
        "money": state.money,
        "next_blind": state.next_blind.value,
        "jokers": [
            {
                "id": joker.id,
                "edition": joker.edition,
                "stickers": list(joker.stickers),
                "perish_rounds": joker.perish_rounds,
            }
            for joker in state.jokers
        ],
        "consumables": list(state.consumables),
        "vouchers": sorted(state.vouchers),
    }
    if state.round is not None:
        r = state.round
        out["round"] = {
            "blind": r.blind.kind.value,
            "target_chips": r.blind.target_chips,
            "chips_scored": r.chips_scored,
            "hands_left": r.hands_left,
            "discards_left": r.discards_left,
            "hand": [card_label(c) for c in r.hand],
            "deck": len(r.deck),
            "discard_pile": len(r.discard_pile),
        }
    if state.shop is not None:
        out["shop"] = {
            "reroll_cost": state.shop.reroll_cost,
            "offers": [
                {
                    "slot": i,
                    "kind": o.kind,
                    "item": o.item_id,
                    "price": offer_price(state, o),
                }
                if o is not None
                else {"slot": i, "kind": "sold", "item": "", "price": 0}
                for i, o in enumerate(state.shop.offers)
            ],
        }
    if state.pack is not None:
        out["pack"] = {
            "pack": state.pack.pack_id,
            "picks_remaining": state.pack.picks_remaining,
            "choices": [
                {
                    "choice": i,
                    "kind": c.kind,
                    "item": c.item_id,
                    "target_pool": c.target_pool,
                    "target_count": c.target_count,
                }
                for i, c in enumerate(state.pack.choices)
            ],
        }
    return out


_SUIT_KEY: dict[Suit, str] = {
    Suit.HEARTS: "hearts",
    Suit.DIAMONDS: "diamonds",
    Suit.CLUBS: "clubs",
    Suit.SPADES: "spades",
}


_SUIT_SYMBOL: dict[Suit, str] = {
    Suit.HEARTS: "♥",
    Suit.DIAMONDS: "♦",
    Suit.CLUBS: "♣",
    Suit.SPADES: "♠",
}


def _card_markup(card: Card) -> str:
    rank = _RANK_LABEL.get(card.rank.value, str(card.rank.value))
    key = _SUIT_KEY[card.suit]
    return f"<{key}>{rank}{_SUIT_SYMBOL[card.suit]}</{key}>"


def _blind_name(kind: str) -> str:
    return f"{kind.capitalize()} Blind"


_BLIND_ORDER = (BlindKind.SMALL, BlindKind.BIG, BlindKind.BOSS)


def _dollars(amount: int) -> str:
    """Money as dollar signs: 3 is "$$$". Zero is "$0" so the field is never blank."""
    return "$" * amount if amount else "$0"


def _reward(store: ContentStore, stake: str, kind: BlindKind, boss_id: str | None) -> int:
    """Base money for beating a blind. A Small Blind pays nothing at Red Stake and above."""
    if kind is BlindKind.BOSS:
        if boss_id is None:
            raise ValueError("no boss is set for this ante")
        return store.blinds[boss_id].reward
    if kind is BlindKind.SMALL and store.stakes[stake].level >= RED_STAKE_LEVEL:
        return 0
    return next(b for b in store.blinds.values() if b.kind == kind.value).reward


def _blind_block(state: RunState, store: ContentStore, kind: BlindKind, label: str) -> str:
    """One blind as the blind template shows it. `label` is Select, Upcoming or Defeated. Only a
    Boss Blind has a note (its effect). The Select blind offers its action on the skip line."""
    if kind is BlindKind.BOSS:
        if state.ante_boss is None:
            raise ValueError("no boss is set for this ante")
        blind = store.blinds[state.ante_boss]
    else:
        blind = next(b for b in store.blinds.values() if b.kind == kind.value)
    values = dict.fromkeys(("target", "reward+", "note", "skip"), "")
    values |= {"name": blind.name, "state": label}
    if label != "Defeated":  # a Defeated blind shows only its name
        if kind is BlindKind.BOSS:
            target = blinds.target_chips(store, state.ante, kind, state.stake, state.ante_boss)
            values["note"] = blind.description
        else:
            target = blinds.target_chips(store, state.ante, kind, state.stake)
        reward = _reward(store, state.stake, kind, state.ante_boss)
        # "$$$+": the + marks money that hands left and jokers can add on top of the base reward.
        values["target"] = str(target)
        values["reward+"] = f"{_dollars(reward)}+" if reward else "$0"
    if label == "Select":
        if kind is BlindKind.BOSS:
            # The boss is never skipped: Up the Ante and the boss's refresh take its place.
            values["skip"] = "<ante>Up the Ante</ante>\nRaise all Blinds\nRefresh Blinds"
        else:
            # draw_tag is the same draw the skip makes, from the same state, so the name is exact.
            tag_id, _ = tags.draw_tag(state, store)
            values["skip"] = f"or {store.tags[tag_id].name} Skip Blind"
    return "\n".join(screens.lines("blind", values))


def _blind_table(state: RunState, store: ContentStore) -> list[str]:
    """The ante_start template at blind select: every blind of the ante. Blinds before next_blind
    are Defeated, next_blind is Select (Enter or Skip acts on it), and later blinds are Upcoming."""
    position = _BLIND_ORDER.index(state.next_blind)
    rows = {}
    for index, kind in enumerate(_BLIND_ORDER):
        label = "Defeated" if index < position else "Select" if index == position else "Upcoming"
        rows[kind.value] = _blind_block(state, store, kind, label)
    skip = "Skip it for its tag with: skip" if state.next_blind is not BlindKind.BOSS else ""
    return screens.lines("ante_start", {"ante": str(state.ante), "skip": skip, **rows})


def _modifier_names(
    edition: str, stickers: Sequence[str], store: ContentStore, perish_rounds: int = 0
) -> list[str]:
    """Edition and sticker names as the game lists them, edition first, colored where the
    wiki colors them (only editions are, in this palette)."""
    mods: list[str] = []
    if edition != "base":
        mods.append(f"<{edition}>{store.editions[edition].name}</{edition}>")
    for sid in stickers:
        sticker = store.stickers[sid]
        extra = f" {perish_rounds}/{sticker.rounds}" if sid == "perishable" else ""
        mods.append(sticker.name + extra)
    return mods


def _joker_row(index: int, joker: JokerInstance, store: ContentStore) -> str:
    d = store.jokers[joker.id]
    mods = _modifier_names(joker.edition, joker.stickers, store, joker.perish_rounds)
    if is_debuffed(joker, store):
        mods.append("debuffed")
    row = f"{index:>2}  {d.name}  <{d.rarity}>{d.rarity}</{d.rarity}>"
    return row + (f"  ({', '.join(mods)})" if mods else "")


def sidebar_lines(state: RunState) -> list[str]:
    """The sidebar: money, ante, round, and hands and discards once a blind is being played (they
    are empty at blind select, so their lines are left out)."""
    r = state.round
    values = {
        "money": f"${state.money}",
        "ante": str(state.ante),
        "max_ante": str(state.rules.max_ante),
        "round": str(state.round_number if r is not None else state.round_number + 1),
        "hands": str(r.hands_left) if r is not None else "",
        "discards": str(r.discards_left) if r is not None else "",
    }
    return screens.lines("sidebar", values)


def _round_status(state: RunState, store: ContentStore) -> list[str]:
    """The blind being played (name, target, reward), its score, and the deck counters. Only
    called while a blind is played."""
    r = state.round
    if r is None:
        raise RuntimeError("invariant: r is None")
    blind_values = {
        "blind": _blind_name(r.blind.kind.value),
        "target": str(r.blind.target_chips),
        "reward": _dollars(_reward(store, state.stake, r.blind.kind, r.blind.boss_id)),
    }
    values = {
        "blind_status": "\n".join(screens.lines("blind_status", blind_values)),
        "chips": f"{r.chips_scored:g}",
        "deck": str(len(r.deck)),
        "discarded": str(len(r.discard_pile)),
    }
    return screens.lines("status", values)


def _hand_line(state: RunState) -> str:
    """The hand with each card's position, counted from 1 as the player types it."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    return "Hand:  " + "  ".join(
        f"{i}:{_card_markup(c)}" for i, c in enumerate(state.round.hand, start=1)
    )


def _state_text(state: RunState, store: ContentStore) -> list[str]:
    """The run as the game shows it: blind, score, deck, hand, jokers, consumables, shop. The
    money, ante, round, hands and discards are in the sidebar (sidebar_lines)."""
    lines: list[str] = _round_status(state, store) if state.round is not None else []
    lines += screens.lines("tags_line", {"tags": ", ".join(store.tags[t].name for t in state.tags)})
    if state.round is None and state.phase is Phase.BLIND_SELECT:
        lines += _blind_table(state, store)
    if state.round is not None:
        lines.append(_hand_line(state))
    total = joker_slots_total(state.rules.joker_slots, state.jokers)
    lines.append(f"Jokers {joker_slots_used(state.jokers)}/{total}")
    lines += [_joker_row(i, j, store) for i, j in enumerate(state.jokers)] or ["   none"]
    lines.append(f"Consumables {len(state.consumables)}/{state.rules.consumable_slots}")
    lines += [f"{i:>2}  {c}" for i, c in enumerate(state.consumables)] or ["   none"]
    if state.shop is not None:
        shop = state.shop
        lines.append(f"Shop (reroll <money>${shop.reroll_cost}</money>)")
        for i, o in enumerate(shop.offers):
            if o is None:
                lines.append(f"{i:>2}  sold")
                continue
            if o.kind == "joker":
                name = store.jokers[o.item_id].name
                mods = _modifier_names(o.edition, o.stickers, store)
                tag = ", ".join(mods) if mods else o.kind
            elif o.kind == "pack":
                name, tag = store.packs[o.item_id].name, ""
            else:
                name, tag = o.item_id, o.kind
            label = f"{name} ({tag})" if tag else name
            lines.append(f"{i:>2}  {label}  <money>${offer_price(state, o)}</money>")
    if state.pack is not None:
        pack = state.pack
        lines.append(f"{store.packs[pack.pack_id].name}, picks left {pack.picks_remaining}")
        lines += [
            f"{i:>2}  {c.item_id} ({c.kind}, targets {c.target_pool} x{c.target_count})"
            for i, c in enumerate(pack.choices)
        ]
    return lines


def with_sidebar(result: dict[str, Any], state: RunState | None) -> dict[str, Any]:
    """The result with the sidebar attached, so render prints it with the output. Nothing is
    attached without a run (before `new`, and after exit)."""
    if state is None or result.get("type") == "exit":
        return result
    return {**result, "sidebar": sidebar_lines(state)}


def render(result: dict[str, Any], color: bool = False) -> list[str]:
    """Turn any command result (ours or the vendored CLIEngine's) into lines of text.
    `color` turns the <key>...</key> markup into ANSI colors; without it the markup is removed.
    A result with a "sidebar" (see with_sidebar) prints those lines first, then a blank line."""
    lines = [line for text in _render_plain(result) for line in text.split("\n")]
    if result.get("sidebar"):
        lines = [*result["sidebar"], "", *lines]
    return [style(line, color) for line in lines]


def _render_plain(result: dict[str, Any]) -> list[str]:
    kind = result.get("type")
    if kind == "text":
        return list(result["lines"])
    if kind == "error":
        return [f"error: {result['message']}"]
    if kind == "help":
        return [result["content"]]
    if kind == "bad_arguments":
        return ["usage:", *(f"  {p}" for p in result["patterns"])]
    if kind == "unknown_command":
        return [f"unknown command {result['command']!r}. Type 'help' for the list."]
    return []  # exit, failed: nothing to show


def _money(amount: int) -> str:
    sign = "+" if amount >= 0 else "-"
    return f"<money>{sign}${abs(amount)}</money>"


def _effect_text(effect: Effect) -> str:
    parts: list[str] = []
    if effect.chips:
        parts.append(f"<chips>+{effect.chips:g} Chips</chips>")
    if effect.mult:
        parts.append(f"<mult>+{effect.mult:g} Mult</mult>")
    if effect.x_mult != 1.0:
        parts.append(f"<xmult>X{effect.x_mult:g} Mult</xmult>")
    if effect.money:
        parts.append(_money(effect.money))
    if effect.counter:
        parts.append(f"scaling {effect.counter:+d}")
    if effect.sell:
        parts.append(f"sell value {effect.sell:+d}")
    return ", ".join(parts)


def _retrigger_suffix(tokens: list[str]) -> tuple[list[str], str]:
    """Split out a `retrigger<n>` token. Returns the other tokens and a label suffix."""
    rest = [t for t in tokens if not (t.startswith("retrigger") and t[9:].isdigit())]
    repeats = [int(t[9:]) for t in tokens if t.startswith("retrigger") and t[9:].isdigit()]
    return rest, f" (retrigger {repeats[0]})" if repeats else ""


def _source_label(
    source: str,
    played: Sequence[Card],
    held: Sequence[Card],
    store: ContentStore,
) -> str:
    """Name one scoring activation from its step source (scoring.py documents the sources):
    `card:<i>[:enhancement|edition|seal:<id>]`, `held:<j>[:enhancement:<id>]`,
    `joker:<id>[:card:<i>|:held:<j>|:edition:<id>]`, each optionally with a `retrigger<n>` token."""
    tokens, suffix = _retrigger_suffix(source.split(":"))
    head = tokens[0]
    if head == "joker":
        name = store.jokers[tokens[1]].name
        tail = tokens[2:]
        if tail[:1] == ["edition"]:
            return f"{name} ({store.editions[tail[1]].name} edition){suffix}"
        if tail[:1] == ["card"]:
            return f"{name} on {_card_markup(played[int(tail[1])])}{suffix}"
        if tail[:1] == ["held"]:
            return f"{name} on held {_card_markup(held[int(tail[1])])}{suffix}"
        return f"{name}{suffix}"
    if head == "card":
        card = _card_markup(played[int(tokens[1])])
        tail = tokens[2:]
        if not tail:
            return f"{card}{suffix}"
        return f"{card}, {_card_extra(tail, store)}{suffix}"
    if head == "held":
        card = _card_markup(held[int(tokens[1])])
        tail = tokens[2:]
        return (
            f"held {card}, {_card_extra(tail, store)}{suffix}" if tail else f"held {card}{suffix}"
        )
    if head == "deck":
        return "Plasma balance (chips and mult averaged)"
    return source


def _card_extra(tail: list[str], store: ContentStore) -> str:
    if len(tail) < 2:
        return ":".join(tail)
    kind, ident = tail[0], tail[1]
    if kind == "enhancement":
        return store.enhancements[ident].name
    if kind == "edition":
        return f"{store.editions[ident].name} edition"
    if kind == "seal":
        return f"{store.seals[ident].name} seal"
    return ":".join(tail)


def score_lines(
    steps: Sequence[ScoreStep],
    played: Sequence[Card],
    held: Sequence[Card],
    store: ContentStore,
) -> list[str]:
    """One line per activation, in scoring order: each scoring card (and its retriggers), its
    enhancement, seal and edition; each held card with a held effect; each joker that adds."""
    lines: list[str] = []
    for activation in steps:
        if activation.effect is None:
            continue  # the hand's base and the Plasma balance: shown in the header or total
        repeat = activation.source.endswith(":repeat")
        source = activation.source[: -len(":repeat")] if repeat else activation.source
        label = _source_label(source, played, held, store)
        if repeat:
            lines.append(f"  {label}: repeats")
            continue
        if activation.copied:
            label = (
                label.replace(" (retrigger", " (copied, retrigger", 1)
                if "(retrigger" in label
                else f"{label} (copied)"
            )
        lines.append(f"  {label}: {_effect_text(activation.effect)}")
    return lines


def before_cash_out_lines(entries: Sequence[tuple[str, int]]) -> list[str]:
    """Rental and Gold cards, settled when the winning hand is played, above the cash out."""
    width = max(len(label) for label, _ in entries)
    return [f"{label:<{width}}  {_money(amount)}" for label, amount in entries]


def cash_out_lines(entries: Sequence[tuple[str, int]]) -> list[str]:
    """The round's payouts, one row each. The header carries the total; the money held is in the
    sidebar. The words come from templates/cash_out.txt."""
    width = max(len(label) for label, _ in entries)
    rows = [f"  {label:<{width}}  {_money(amount)}" for label, amount in entries]
    total = sum(amount for _, amount in entries)
    return [screens.cash_out_row("header", {"total": _money(total)}), *rows]


def _step_lines(
    action: Action,
    state: RunState,
    info: dict[str, Any],
    played: Sequence[Card],
    store: ContentStore,
) -> dict[str, Any]:
    lines = [describe(action)]
    if isinstance(action, PlayCards):
        steps = info["steps"]
        base = steps[0]
        lines.append(
            f"{info['hand_type']}: base <chips>{base.chips:g} Chips</chips> x "
            f"<mult>{base.mult:g} Mult</mult>"
        )
        lines += score_lines(steps, played, info.get("held", ()), store)
        last = steps[-1]
        lines.append(
            f"= <chips>{last.chips:g}</chips> x <mult>{last.mult:g}</mult> = {info['score']} "
            f"points. Chips {info['chips_scored']}/{info['target_chips']}."
        )
    elif isinstance(action, Discard):
        lines.append(f"discarded {info['discarded']}.")
        if state.round is not None:  # the cards held after the discard
            lines.append(_hand_line(state))
    elif isinstance(action, SelectBlind) and action.skip:
        tag = store.tags[info["tag"]]
        lines.append(f"skipped the {_blind_name(info['skipped'])}: gained {tag.name}.")
    elif isinstance(action, SelectBlind) and state.round is not None:
        # Entering a blind shows its target and the drawn hand, without a separate state command.
        lines += _round_status(state, store) + [_hand_line(state)]
    elif isinstance(action, RerollBoss):
        lines.append(f"boss is now {store.blinds[state.ante_boss or ''].name}.")
    if info.get("before_cash_out"):
        lines += before_cash_out_lines(info["before_cash_out"])
    if "cash_out" in info:
        lines += cash_out_lines(info["cash_out"])
    if state.phase.value in ("won", "lost"):
        lines.append(f"Run {state.phase.value} at ante {state.ante}.")
    else:
        lines.append(
            f"ante {state.ante}  phase {state.phase.value}  money <money>${state.money}</money>"
        )
    if state.phase is Phase.BLIND_SELECT and state.next_blind is BlindKind.SMALL:
        lines += _blind_table(state, store)  # the start of an ante: show its blinds
    return _text(*lines)
