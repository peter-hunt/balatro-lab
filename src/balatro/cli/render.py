"""Turn command results and the run into text: state, blinds, jokers, scores and cash-out lines."""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from balatro import blinds, consumables, screens, tags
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
from balatro.cli.session import _RANK_LABEL, _text, card_label
from balatro.content.registry import ContentStore
from balatro.display import style
from balatro.economy import RED_STAKE_LEVEL
from balatro.enums import BlindKind, HandType, Phase, Suit
from balatro.joker_classes.random_jokers import RANK_ORDER, SUIT_ORDER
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
                for i, o in enumerate(state.shop.offers, start=1)  # slots count from 1, as typed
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
                for i, c in enumerate(state.pack.choices, start=1)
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


def _idx(i: int) -> str:
    """A slot or position number as the player types it, counted from 1."""
    return f"<index>{i:>2}</index>"


def _heading(text: str) -> str:
    """A section heading, drawn as a pill so it stands out from the rows under it."""
    return f"<heading>{text}</heading>"


def _hints(rows: Sequence[tuple[str, str]]) -> list[str]:
    """Command hints under a screen: the command in the command color, then what it does."""
    width = max(len(command) for command, _ in rows)
    return [
        f"  <cmd>{command}</cmd>{' ' * (width - len(command))}  <dim>{what}</dim>"
        for command, what in rows
    ]


_KIND_NAME = {
    "joker": "Joker",
    "tarot": "Tarot",
    "planet": "Planet",
    "spectral": "Spectral",
    "voucher": "Voucher",
    "pack": "Pack",
    "playing_card": "Playing Card",
}


def _kind_tag(kind: str, item_id: str, store: ContentStore) -> str:
    """The kind of an item in its color: a joker shows its rarity ("Common Joker")."""
    name = _KIND_NAME.get(kind, kind.capitalize())
    if kind == "pack":
        return ""  # the name already says Pack
    if kind == "joker" and item_id in store.jokers:
        rarity = store.jokers[item_id].rarity
        return f"<{rarity}>{rarity.capitalize()} {name}</{rarity}>"
    if kind in ("joker", "tarot", "planet", "spectral", "voucher"):
        return f"<{kind}>{name}</{kind}>"
    return name


def _row(*parts: str) -> str:
    """Row cells joined by two spaces, empty cells left out."""
    return "  ".join(part for part in parts if part)


def _paid(amount: int) -> str:
    """" for $5", or nothing when it cost nothing."""
    return f" for <money>${amount}</money>" if amount > 0 else ""


def _consumable_kind(item_id: str, store: ContentStore) -> str:
    for kind, table in (
        ("tarot", store.tarots),
        ("planet", store.planets),
        ("spectral", store.spectrals),
    ):
        if item_id in table:
            return kind
    return "tarot"


def _consumable_name(item_id: str, store: ContentStore) -> str:
    return _item_name(_consumable_kind(item_id, store), item_id, store)


def _blind_name(kind: str) -> str:
    return f"{kind.capitalize()} Blind"


def _blind_title(kind: BlindKind, boss_id: str | None, store: ContentStore) -> str:
    """"Small Blind", "Big Blind", or the boss's own name."""
    if kind is BlindKind.BOSS and boss_id is not None:
        return store.blinds[boss_id].name
    return _blind_name(kind.value)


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
    # Select is the blind to act on (green); Upcoming and Defeated are set back (dim).
    tone = "ok" if label == "Select" else "dim"
    values |= {"name": blind.name, "state": f"<{tone}>{label}</{tone}>"}
    if label == "Defeated":
        values["name"] = f"<dim>{blind.name}</dim>"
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
            values["skip"] = "<ante>Up the Ante</ante>\nRaise All Blinds\nRefresh Blinds"
        else:
            # draw_tag is the same draw the skip makes, from the same state, so the name is exact.
            tag_id, _ = tags.draw_tag(state, store)
            values["skip"] = f"Skip for: {store.tags[tag_id].name}"
    return "\n".join(screens.lines("blind", values))


def _blind_table(state: RunState, store: ContentStore) -> list[str]:
    """The ante_start template at blind select: every blind of the ante. Blinds before next_blind
    are Defeated, next_blind is Select (Enter or Skip acts on it), and later blinds are Upcoming."""
    position = _BLIND_ORDER.index(state.next_blind)
    rows = {}
    for index, kind in enumerate(_BLIND_ORDER):
        label = "Defeated" if index < position else "Select" if index == position else "Upcoming"
        rows[kind.value] = _blind_block(state, store, kind, label)
    name = _blind_title(state.next_blind, state.ante_boss, store)
    hints = [("select (sel)", f"Play the {name}")]
    if state.next_blind is not BlindKind.BOSS:
        tag_id, _ = tags.draw_tag(state, store)
        hints.append(("skip", f"Skip it for the {store.tags[tag_id].name}"))
    hints.append(("state (st)", "Your jokers, consumables and tags"))
    values = {"ante": str(state.ante), "hints": "\n".join(_hints(hints)), **rows}
    return screens.lines("ante_start", values)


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


def joker_target(joker: JokerInstance, state: RunState | None) -> str | None:
    """What a joker that picks something each round is set to now, as markup: To Do List's poker
    hand, Mail-In Rebate's rank, Castle's suit. None when it picks nothing."""
    if state is None:
        return None
    # The run holds the current pick; it changes at the end of a round, so the shop shows the
    # one for the next blind.
    if joker.id == "to_do_list" and state.todo_hand is not None:
        return f"<hand_type>{_hand_name(state.todo_hand)}</hand_type>"
    if joker.id == "mail_in_rebate" and state.mail_rank is not None:
        return _RANK_LABEL.get(state.mail_rank.value, str(state.mail_rank.value))
    if joker.id == "ancient_joker" and joker.counter:
        suit = SUIT_ORDER[joker.counter - 1]
        return f"<{_SUIT_KEY[suit]}>{_SUIT_SYMBOL[suit]}</{_SUIT_KEY[suit]}>"
    if joker.id == "the_idol" and joker.counter:
        code = joker.counter - 1
        rank, suit = RANK_ORDER[code % len(RANK_ORDER)], SUIT_ORDER[code // len(RANK_ORDER)]
        label = _RANK_LABEL.get(rank.value, str(rank.value))
        return f"<{_SUIT_KEY[suit]}>{label}{_SUIT_SYMBOL[suit]}</{_SUIT_KEY[suit]}>"
    if joker.id == "castle" and state.castle_suit is not None:
        key = _SUIT_KEY[state.castle_suit]
        return f"<{key}>{_SUIT_SYMBOL[state.castle_suit]}</{key}>"
    return None


def _hand_name(hand_type: HandType) -> str:
    return hand_type.value.replace("_", " ").title()


def joker_text(joker: JokerInstance, state: RunState | None, store: ContentStore) -> str:
    """The joker's text with its round choice filled in ([Poker Hand], [rank], [suit])."""
    text = store.jokers[joker.id].text
    target = joker_target(joker, state)
    text = text.replace("[rank] of [suit]", target or "a random card until a blind starts")
    for placeholder in ("[Poker Hand]", "[rank]", "[suit]"):
        if placeholder in text:
            text = text.replace(placeholder, target or "random until a blind starts", 1)
    return text


def _joker_row(
    index: int, joker: JokerInstance, store: ContentStore, state: RunState | None = None
) -> str:
    d = store.jokers[joker.id]
    mods = _modifier_names(joker.edition, joker.stickers, store, joker.perish_rounds)
    if is_debuffed(joker, store):
        mods.append("Debuffed")
    row = f"{_idx(index)}  {d.name}  <{d.rarity}>{d.rarity.capitalize()}</{d.rarity}>"
    row += f"  ({', '.join(mods)})" if mods else ""
    target = joker_target(joker, state)
    return row + (f"  \u2192 {target}" if target else "")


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
    items = [line for line in screens.lines("sidebar", values) if line.strip()]
    return [" <dim>\u00b7</dim> ".join(items)]


def _round_status(state: RunState, store: ContentStore) -> list[str]:
    """The blind being played (name, target, reward), its score, and the deck counters. Only
    called while a blind is played."""
    r = state.round
    if r is None:
        raise RuntimeError("invariant: r is None")
    blind_values = {
        "blind": _blind_title(r.blind.kind, r.blind.boss_id, store),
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


def _card_cell(card: Card) -> str:
    """One card as a fixed-width face (5 columns), so the index row lines up under it."""
    if card.is_stone():
        return "<dim> St  </dim>"
    rank = _RANK_LABEL.get(card.rank.value, str(card.rank.value))
    key = _SUIT_KEY[card.suit]
    return f"<{key}> {rank + _SUIT_SYMBOL[card.suit]:<3} </{key}>"


def card_mods(card: Card) -> str:
    """A card's enhancement, edition and seal, comma separated: "Steel, Foil, Red Seal"."""
    mods = [
        card.enhancement.replace("_", " ").title() if card.enhancement else "",
        card.edition.replace("_", " ").title() if card.edition else "",
        f"{card.seal.title()} Seal" if card.seal else "",
    ]
    return ", ".join(m for m in mods if m)


def _card_notes(cards: Sequence[Card]) -> str:
    """Enhancement, edition and seal of the cards that have any, by position: "2 Steel, Foil"."""
    notes = []
    for i, card in enumerate(cards, start=1):
        text = card_mods(card)
        if text:
            notes.append(f"<index>{i}</index> {text}")
    return "   ".join(notes)


def _cards_rows(cards: Sequence[Card], title: str) -> str:
    """Cards in one row, their positions (counted from 1) in a row under them."""
    faces = " ".join(_card_cell(c) for c in cards)
    numbers = " ".join(f"<index>{i:^5}</index>" for i in range(1, len(cards) + 1))
    rows = f"{_heading(title)}\n{faces}\n{numbers}"
    notes = _card_notes(cards)
    return f"{rows}\n{notes}" if notes else rows


def blind_hints(state: RunState) -> list[str]:
    """The controls while a blind is played, under the hand. `use` is listed only when a
    consumable is held."""
    rows = [
        ("play (p) N...", "Play up to 5 cards by position, scored in the order typed"),
        ("discard (d) N...", "Discard up to 5 cards"),
    ]
    if state.consumables:
        rows.append(("use (u) N [cards]", "Use consumable N, on hand cards if it needs them"))
    rows += [
        ("sort rank|suit", "Order the hand"),
        ("score N...", "Preview a hand without playing it"),
    ]
    return _hints(rows)


def _hand_lines(state: RunState) -> str:
    """The held cards in a row with their positions under them, counted from 1 as typed."""
    if state.round is None:
        raise RuntimeError("invariant: state.round is None")
    return _cards_rows(state.round.hand, "Hand")


def _item_name(kind: str, item_id: str, store: ContentStore) -> str:
    """Display name of a shop or pack item of any kind."""
    tables: dict[str, Any] = {
        "joker": store.jokers,
        "tarot": store.tarots,
        "planet": store.planets,
        "spectral": store.spectrals,
        "voucher": store.vouchers,
        "pack": store.packs,
    }
    table = tables.get(kind)
    if table is not None and item_id in table:
        return str(table[item_id].name)
    return item_id


def _item_text(kind: str, item_id: str, store: ContentStore) -> str:
    """One line of what an item does, where the content has text for it."""
    if kind == "joker" and item_id in store.jokers:
        return store.jokers[item_id].text
    if kind == "voucher" and item_id in store.vouchers:
        return store.vouchers[item_id].text
    if kind == "planet" and item_id in store.planets:
        hand = store.hands[store.planets[item_id].hand]
        return f"Level up {hand.name}: +{hand.level_mult} Mult, +{hand.level_chips} Chips"
    if kind == "tarot" and item_id in store.tarots:
        return store.tarots[item_id].text
    if kind == "spectral" and item_id in store.spectrals:
        return store.spectrals[item_id].text
    if kind == "pack" and item_id in store.packs:
        pack = store.packs[item_id]
        noun, then = _PACK_CONTENTS.get(pack.kind, (pack.kind, ""))
        return f"Choose {pack.picks} of {pack.shown} {noun}{then}"
    return ""


_PACK_CONTENTS = {
    "arcana": ("Tarot cards", ", used at once"),
    "celestial": ("Planet cards", ", used at once"),
    "spectral": ("Spectral cards", ", used at once"),
    "standard": ("playing cards", " to add to your deck"),
    "buffoon": ("Jokers", ""),
}


def targets_text(low: int, high: int) -> str:
    """"1 card", "2 cards", "1 to 3 cards"."""
    if low == high:
        return f"{high} card{'' if high == 1 else 's'}"
    return f"{low} to {high} cards"


def target_hint(item_id: str, store: ContentStore) -> str:
    """How many hand cards a consumable acts on: "1 to 3 cards", or "" when none."""
    low, high = consumables.target_bounds(store, item_id)
    return targets_text(low, high) if high else ""


def _empty_slot(state: RunState, store: ContentStore, slot: int) -> str:
    """What an emptied shop slot says: Sold (card slots), Opened (packs) or Redeemed (vouchers)."""
    if state.shop is None or store.shop is None or slot < state.shop.random_slots:
        return "Sold"
    return "Opened" if slot < state.shop.random_slots + store.shop.pack_slots else "Redeemed"


def shop_lines(state: RunState, store: ContentStore) -> list[str]:
    """The shop screen: every offer with name, kind, price and text, and how to act or leave."""
    if state.shop is None:
        raise RuntimeError("invariant: state.shop is None")
    shop = state.shop
    lines = [
        f"{_heading('Shop')} Reroll <money>${shop.reroll_cost}</money>",
        "",
    ]
    for i, o in enumerate(shop.offers, start=1):
        if o is None:
            lines.append(f"{_idx(i)}  <dim>{_empty_slot(state, store, i - 1)}</dim>")
            continue
        name = _item_name(o.kind, o.item_id, store)
        mods = _modifier_names(o.edition, o.stickers, store) if o.kind == "joker" else []
        extra = f"  ({', '.join(mods)})" if mods else ""
        flag = "  <dim>(Not implemented)</dim>" if not o.implemented else ""
        kind = _kind_tag(o.kind, o.item_id, store)
        price = f"<money>${offer_price(state, o)}</money>"
        lines.append(_row(_idx(i), name, f"{kind}{extra}".strip(), price) + flag)
        text = _item_text(o.kind, o.item_id, store)
        if text:
            lines += [f"      {text}", ""]
    if lines[-1] != "":
        lines.append("")
    lines += _hints(
        [
            ("buy (b) N", "Buy that offer (a pack opens at once)"),
            ("sell (s) N", "Sell joker N (sell c N: consumable N)"),
            ("use (u) N", "Use consumable N (one with no target cards)"),
            ("reroll (r)", "New cards for the random slots"),
            ("leave (l)", "Finish shopping and go to the next blind"),
        ]
    )
    return lines


def pack_lines(state: RunState, store: ContentStore) -> list[str]:
    """The open pack: its choices and the only things you can do until you pick or skip."""
    if state.pack is None:
        raise RuntimeError("invariant: state.pack is None")
    pack = state.pack
    lines = [
        f"{_heading(store.packs[pack.pack_id].name)} Picks left {pack.picks_remaining} · "
        "<dim>the shop is locked until you pick or skip</dim>",
        "",
    ]
    if pack.hand:  # Arcana and Spectral: the cards the picks act on
        lines += [_cards_rows(pack.hand, "Cards from your deck"), ""]
    for i, c in enumerate(pack.choices, start=1):
        label = _item_name(c.kind, c.item_id, store)
        if c.kind == "playing_card" and c.card is not None:
            label = _card_markup(c.card)
            mods = card_mods(c.card)
            label += f"  ({mods})" if mods else ""
        need = ""
        if c.target_count:
            pool = "the cards above" if pack.hand else f"your {c.target_pool}"
            count = (
                target_hint(c.item_id, store)
                if c.kind in ("tarot", "spectral")
                else f"{c.target_count} card{'' if c.target_count == 1 else 's'}"
            )
            need = f"  Select {count} from {pool}"
        flag = "  <dim>(Not implemented)</dim>" if not c.implemented else ""
        kind = "" if c.kind == "playing_card" else _kind_tag(c.kind, c.item_id, store)
        lines.append(_row(_idx(i), label, kind) + need + flag)
        text = _item_text(c.kind, c.item_id, store)
        if text:
            lines += [f"      {text}", ""]
    if lines[-1] != "":
        lines.append("")
    rows = [("N", "Take choice N (same as pick N)")]
    if any(c.target_count for c in pack.choices):
        where = "above" if pack.hand else "in your hand"
        rows.append(("N 1 3", f"Take choice N, used on cards 1 and 3 {where}"))
    rows.append(("skip", "Leave the pack without taking anything"))
    lines += _hints(rows)
    return lines


def _shop_or_pack_lines(state: RunState, store: ContentStore) -> list[str]:
    """An open pack hides the shop (nothing else can be done until it is resolved)."""
    if state.pack is not None:
        return pack_lines(state, store)
    if state.shop is not None:
        return shop_lines(state, store)
    return []


def hands_lines(state: RunState | None, store: ContentStore, levels: dict[Any, Any]) -> list[str]:
    """Every poker hand with its level, chips, mult and times played. Secret hands show ???
    until played once in this run."""
    played = state.played_hands if state is not None else frozenset()
    counts = state.hand_play_counts if state is not None else {}
    lines = [f"<dim>{'Hand':<18} {'Lvl':>3}  {'Chips':>5} x {'Mult':<4}  Played</dim>"]
    for hand_type in sorted(levels, key=lambda h: list(store.hands).index(h.value)):
        d = store.hands[hand_type.value]
        if d.secret and hand_type not in played:
            lines.append(f"<dim>{'???':<18} {'?':>3}  {'?':>5} x {'?':<4}  -</dim>")
            continue
        lv = levels[hand_type]
        lines.append(
            f"<hand_type>{d.name:<18}</hand_type> {lv.level:>3}  <chips>{lv.chips:>5}</chips> x "
            f"<mult>{lv.mult:<4}</mult>  {counts.get(hand_type, 0)}"
        )
    return lines


def consumable_lines(state: RunState, store: ContentStore) -> list[str]:
    """The consumables held: slot, name, kind, the cards it needs, then its text, dimmed."""
    lines: list[str] = []
    for i, c in enumerate(state.consumables, start=1):
        kind = _consumable_kind(c, store)
        hint = target_hint(c, store)
        need = f"  <dim>select {hint}</dim>" if hint else ""
        lines.append(f"{_idx(i)}  {_consumable_name(c, store)}  {_kind_tag(kind, c, store)}{need}")
        text = _item_text(kind, c, store)
        if text:
            lines.append(f"      <dim>{text}</dim>")
    return lines


def _state_text(state: RunState, store: ContentStore) -> list[str]:
    """The run as the game shows it: blind, score, deck, hand, jokers, consumables, shop. The
    money, ante, round, hands and discards are in the sidebar (sidebar_lines)."""
    lines: list[str] = _round_status(state, store) if state.round is not None else []
    lines += screens.lines("tags_line", {"tags": ", ".join(store.tags[t].name for t in state.tags)})
    if state.round is None and state.phase is Phase.BLIND_SELECT:
        lines += _blind_table(state, store)
    if state.round is not None:
        lines += ["", _hand_lines(state), "", *blind_hints(state)]
    total = joker_slots_total(state.rules.joker_slots, state.jokers)
    lines += ["", f"{_heading('Jokers')} {joker_slots_used(state.jokers)}/{total}"]
    lines += [_joker_row(i, j, store, state) for i, j in enumerate(state.jokers, start=1)] or [
        "  <dim>None</dim>"
    ]
    slots = state.rules.consumable_slots
    lines += ["", f"{_heading('Consumables')} {len(state.consumables)}/{slots}"]
    lines += consumable_lines(state, store) or ["  <dim>None</dim>"]
    extra = _shop_or_pack_lines(state, store)
    if extra:
        lines += ["", *extra]
    while lines and lines[0] == "":  # no blank line above the first section
        lines.pop(0)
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
    styled = [style(line, color) for line in lines]
    return styled if color else [line.rstrip() for line in styled]


def _render_plain(result: dict[str, Any]) -> list[str]:
    kind = result.get("type")
    if kind == "text":
        return list(result["lines"])
    if kind == "error":
        message = str(result["message"])
        return [f"<error>Error:</error> {message[:1].upper()}{message[1:]}"]
    if kind == "help":
        return [result["content"]]
    if kind == "bad_arguments":
        return ["Usage:", *(f"  <cmd>{p}</cmd>" for p in result["patterns"])]
    if kind == "unknown_command":
        return [
            f"<error>Error:</error> Unknown command {result['command']!r}. "
            "Type <cmd>help</cmd> for the list."
        ]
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
    if kind == "lucky":
        return "Lucky"
    return ":".join(tail)


def _merge_card_money(steps: Sequence[ScoreStep]) -> list[ScoreStep]:
    """One money line per card trigger: a Lucky Card's $20 and its seal's money (Gold Seal $3)
    paid in the same trigger are shown together, as +$23. The source of a merged step is the
    Lucky step's with `+seal:<id>` appended."""
    out: list[ScoreStep] = []
    for step in steps:
        prev = out[-1] if out else None
        head, _, seal = step.source.rpartition(":seal:")
        effect = step.effect
        if (
            prev is not None
            and prev.effect is not None
            and effect is not None
            and seal
            and prev.source == f"{head}:lucky:money"
            and effect == Effect(money=effect.money)
        ):
            out[-1] = replace(
                prev,
                source=f"{prev.source}+seal:{seal}",
                effect=replace(prev.effect, money=prev.effect.money + effect.money),
            )
            continue
        out.append(step)
    return out


def score_lines(
    steps: Sequence[ScoreStep],
    played: Sequence[Card],
    held: Sequence[Card],
    store: ContentStore,
) -> list[str]:
    """One line per activation, in scoring order: each scoring card (and its retriggers), its
    enhancement, seal and edition; each held card with a held effect; each joker that adds."""
    lines: list[str] = []
    merged = _merge_card_money(steps)
    for activation in merged:
        if activation.effect is None:
            continue  # the hand's base and the Plasma balance: shown in the header or total
        repeat = activation.source.endswith(":repeat")
        source = activation.source[: -len(":repeat")] if repeat else activation.source
        seals = source.split("+seal:")
        label = _source_label(seals[0], played, held, store)
        for seal in seals[1:]:
            label += f" + {store.seals[seal].name} seal"
        if repeat:
            lines.append(f"  {label}: repeats")
            continue
        if activation.copied:
            label = (
                label.replace(" (retrigger", " (copied, retrigger", 1)
                if "(retrigger" in label
                else f"{label} (copied)"
            )
        text = _effect_text(activation.effect)
        if text:  # an enhancement with nothing to add this trigger (Lucky before its rolls)
            lines.append(f"  {label}: {text}")
    return lines


def before_cash_out_lines(entries: Sequence[tuple[str, int]]) -> list[str]:
    """Rental and Gold cards, settled when the winning hand is played. They are paid before the
    cash out and are not part of it, so they are listed on their own, above it."""
    width = max(len(label) for label, _ in entries)
    return [f"{label:<{width}}  {_money(amount)}" for label, amount in entries]


def cash_out_lines(entries: Sequence[tuple[str, int]]) -> list[str]:
    """The round's payouts, one row each. The header carries the total; the money held is in the
    sidebar. The words come from templates/cash_out.txt."""
    width = max(len(label) for label, _ in entries)
    rows = [f"  {label:<{width}}  {_money(amount)}" for label, amount in entries]
    total = sum(amount for _, amount in entries)
    return [screens.cash_out_row("header", {"total": _money(total)}), *rows]


def _cards_text(cards: Sequence[Card]) -> str:
    return " ".join(_card_markup(c) for c in cards)


def _level_up_text(state: RunState, store: ContentStore, planet_id: str) -> str:
    """"Pair is now level 3." for a planet used in `state`."""
    hand = store.hands[store.planets[planet_id].hand]
    return f"{hand.name} is now level {state.hand_levels[HandType(hand.id)].level}."


def _feedback(
    action: Action,
    before: RunState,
    after: RunState,
    info: dict[str, Any],
    store: ContentStore,
) -> list[str]:
    """What the action did, in words, from the states before and after it. These lines open
    every result, so a command never succeeds silently."""
    ok = "<ok>\u2713</ok>"
    spent = before.money - after.money
    if isinstance(action, BuyOffer | OpenPack) and before.shop is not None:
        offer = before.shop.offers[action.slot]
        if offer is None:
            return []
        name = _item_name(offer.kind, offer.item_id, store)
        price = _paid(offer_price(before, offer))
        if isinstance(action, OpenPack):
            return [f"{ok} Opened {name}{price}."]
        if offer.kind == "voucher":
            return [f"{ok} Redeemed {name}{price}."]
        mods = []
        if offer.kind == "joker":
            mods = _modifier_names(offer.edition, offer.stickers, store)
        extra = f" ({', '.join(mods)})" if mods else ""
        where = (
            f"It is in joker slot {len(after.jokers)}."
            if offer.kind == "joker"
            else f"It is in consumable slot {len(after.consumables)}."
        )
        return [f"{ok} Bought {name}{extra}{price}. {where}"]
    if isinstance(action, PickPackItem) and before.pack is not None:
        choice = before.pack.choices[action.choice]
        name = _item_name(choice.kind, choice.item_id, store)
        if choice.kind == "joker":
            return [f"{ok} Took {name}. It is in joker slot {len(after.jokers)}."]
        if choice.kind == "playing_card" and choice.card is not None:
            return [f"{ok} Added {_card_markup(choice.card)} to your deck."]
        if choice.kind == "planet":
            return [f"{ok} Used {name}. {_level_up_text(after, store, choice.item_id)}"]
        on = ""
        cards = before.round.hand if before.round is not None else before.pack.hand
        if action.targets:
            on = f" on {_cards_text([cards[i] for i in action.targets])}"
        return [f"{ok} Used {name}{on}."]
    if isinstance(action, SkipPack):
        return [f"{ok} Skipped the pack."]
    if isinstance(action, Reroll):
        return [f"{ok} Rerolled the shop{_paid(spent) if spent > 0 else ' (free)'}."]
    if isinstance(action, LeaveShop):
        return [f"{ok} Left the shop."]
    if isinstance(action, SellJoker):
        name = store.jokers[before.jokers[action.slot].id].name
        return [f"{ok} Sold {name} for <money>${after.money - before.money}</money>."]
    if isinstance(action, SellConsumable):
        name = _consumable_name(before.consumables[action.slot], store)
        return [f"{ok} Sold {name} for <money>${after.money - before.money}</money>."]
    if isinstance(action, UseConsumable):
        item = before.consumables[action.slot]
        text = f"{ok} Used {_consumable_name(item, store)}"
        if action.targets and before.round is not None:
            text += f" on {_cards_text([before.round.hand[i] for i in action.targets])}"
        text += "."
        if item in store.planets:
            text += f" {_level_up_text(after, store, item)}"
        return [text]
    if isinstance(action, MoveJoker | MoveConsumable):
        what = "joker" if isinstance(action, MoveJoker) else "consumable"
        name = (
            store.jokers[before.jokers[action.src].id].name
            if isinstance(action, MoveJoker)
            else _consumable_name(before.consumables[action.src], store)
        )
        return [f"{ok} Moved {name} from {what} slot {action.src + 1} to slot {action.dst + 1}."]
    if isinstance(action, RerollBoss):
        boss = store.blinds[after.ante_boss or ""].name
        return [f"{ok} Rerolled the boss{_paid(spent)}. It is now {boss}."]
    if isinstance(action, SelectBlind):
        if action.skip:
            tag = store.tags[info["tag"]]
            return [f"{ok} Skipped the {_blind_name(info['skipped'])}. Gained {tag.name}."]
        if after.round is not None:
            blind = after.round.blind
            return [f"{ok} Entered the {_blind_title(blind.kind, blind.boss_id, store)}."]
    return []


def _created(action: Action, before: RunState, after: RunState, store: ContentStore) -> list[str]:
    """Names of jokers and consumables that appeared through this action's effects (The High
    Priestess's planets, Judgement's joker, a Purple Seal's tarot...), not counting the item the
    action itself bought or took."""
    had = list(before.consumables)
    if isinstance(action, UseConsumable):
        del had[action.slot]
    new_items = Counter(after.consumables) - Counter(had)
    new_jokers = Counter(j.id for j in after.jokers) - Counter(j.id for j in before.jokers)
    own: str | None = None
    if isinstance(action, BuyOffer) and before.shop is not None:
        offer = before.shop.offers[action.slot]
        own = offer.item_id if offer is not None else None
    elif isinstance(action, PickPackItem) and before.pack is not None:
        own = before.pack.choices[action.choice].item_id
    for bag in (new_items, new_jokers):
        if own is not None and bag[own] > 0:
            bag[own] -= 1
    names = [_consumable_name(c, store) for c in new_items.elements()]
    names += [store.jokers[j].name for j in new_jokers.elements()]
    return names


def _step_lines(
    action: Action,
    before: RunState,
    state: RunState,
    info: dict[str, Any],
    store: ContentStore,
) -> dict[str, Any]:
    lines = _feedback(action, before, state, info, store)
    created = _created(action, before, state, store)
    if created:
        lines.append(f"<ok>\u2713</ok> Created {', '.join(created)}.")
    if isinstance(action, PlayCards) and before.round is not None:
        played = tuple(before.round.hand[i] for i in action.indices)
        lines.insert(0, f"<ok>\u2713</ok> Played {_cards_text(played)}.")
        steps = info["steps"]
        base = steps[0]
        lines.append(
            f"<hand_type>{store.hands[info['hand_type']].name}</hand_type>: "
            f"base <chips>{base.chips:g} Chips</chips> x "
            f"<mult>{base.mult:g} Mult</mult>"
        )
        lines += score_lines(steps, played, info.get("held", ()), store)
        last = steps[-1]
        left = ""
        if state.round is not None and state.phase is Phase.PLAYING:
            r = state.round
            left = (
                f" Hands left <hands>{r.hands_left}</hands>,"
                f" discards <discards>{r.discards_left}</discards>."
            )
        lines.append(
            f"= <chips>{last.chips:g}</chips> x <mult>{last.mult:g}</mult> = {info['score']} "
            f"points. Round Score {info['chips_scored']}/{info['target_chips']}.{left}"
        )
    elif isinstance(action, Discard) and before.round is not None:
        gone = [before.round.hand[i] for i in action.indices]
        lines.append(f"<ok>\u2713</ok> Discarded {_cards_text(gone)}.")
        if state.round is not None:  # the cards held after the discard
            lines.append(_hand_lines(state))
    elif isinstance(action, SelectBlind) and not action.skip and state.round is not None:
        # Entering a blind shows its target and the drawn hand, without a separate state command.
        for joker in state.jokers:
            target = joker_target(joker, state)
            if target:
                lines.append(f"{store.jokers[joker.id].name} is set to {target} this round.")
        lines += _round_status(state, store) + ["", _hand_lines(state), "", *blind_hints(state)]
    if isinstance(action, PlayCards) and state.round is not None and state.phase is Phase.PLAYING:
        lines += ["", _hand_lines(state)]  # the cards held now, after the draw
    if state.consumables != before.consumables and not isinstance(action, PlayCards | Discard):
        slots = state.rules.consumable_slots
        lines += ["", f"{_heading('Consumables')} {len(state.consumables)}/{slots}"]
        lines += consumable_lines(state, store) or ["  <dim>None</dim>"]
    if info.get("before_cash_out"):
        lines += ["", *before_cash_out_lines(info["before_cash_out"])]
    if "cash_out" in info:
        lines += ["", *cash_out_lines(info["cash_out"])]
    if state.phase is Phase.WON:
        lines.append(f"<ok>Run won at Ante {state.ante}.</ok>")
    elif state.phase is Phase.LOST:
        lines.append(f"<error>Run lost at Ante {state.ante}.</error>")
    if state.phase is Phase.BLIND_SELECT and (
        state.next_blind is BlindKind.SMALL or isinstance(action, LeaveShop)
    ):
        lines += ["", *_blind_table(state, store)]  # the start of an ante: show its blinds
    extra = _shop_or_pack_lines(state, store)  # entering the shop, buying, opening, picking
    if extra:
        lines += ["", *extra]
    return _text(*lines)
