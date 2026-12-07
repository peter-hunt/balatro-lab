"""Booster packs: rolled when opened, then one pick (or more, for Mega) or a skip.

While a pack is open, RunState.pack is set and legal_actions offers only pack actions. The
phase stays SHOP, and the pack returns to the shop when closed (picks used up, or skipped).

Pack contents are drawn with the run's rng, from the pools in content: tarots and spectrals
(uniform), planets (uniform over the unlocked ones) and jokers (by rarity, then uniform, as in
the shop). The chances inside each pool are not in the wiki pages, so they are uniform here
(see docs/shop.md, section 8).

Standard packs offer random playing cards: rank and suit uniform, then the enhancement, seal and
edition chances from shop.yaml (pack_card_*_pct, unverified). A taken card joins the run's deck.

A choice the engine cannot apply yet is shown but marked implemented=False, so it cannot be
picked. Tarot and spectral effects that need jokers are not written yet.
"""
from __future__ import annotations

from dataclasses import replace

from balatro import consumables, modifiers, shop, vouchers
from balatro.blinds import BlindInfo
from balatro.cards import Card, Deck
from balatro.consumables import RANDOM_EDITIONS, apply_planet, planet_unlocked
from balatro.content.registry import ContentStore
from balatro.enums import BlindKind, Phase, Rank, Suit
from balatro.jokers import NEGATIVE, joker_slots_total, joker_slots_used, make_joker
from balatro.rng import RngState, stream_key
from balatro.state import PackChoice, PackState, RoundState, RunState


def _chance(rng: RngState, key: str, pct: float) -> tuple[bool, RngState]:
    """One draw: True with probability pct / 100."""
    index, rng = rng.draw_weighted(key, [100.0 - pct, pct])
    return index == 1, rng


def _roll_playing_card(state: RunState, store: ContentStore, key: str) -> tuple[Card, RunState]:
    """A random playing card for a Standard pack (rank and suit uniform; modifiers by shop.yaml)."""
    odds = store.shop
    if odds is None:
        raise RuntimeError("shop.yaml is not loaded")
    rng = state.rng
    rank_index, rng = rng.draw_index(key, len(Rank))
    suit_index, rng = rng.draw_index(key, len(Suit))
    enhancement = seal = edition = None
    has, rng = _chance(rng, key, odds.pack_card_enhance_pct)
    if has:
        ids = list(store.enhancements)
        index, rng = rng.draw_index(key, len(ids))
        enhancement = ids[index]
    has, rng = _chance(rng, key, odds.pack_card_seal_pct)
    if has:
        ids = list(store.seals)
        index, rng = rng.draw_index(key, len(ids))
        seal = ids[index]
    has, rng = _chance(rng, key, odds.pack_card_edition_pct)
    if has:
        index, rng = rng.draw_index(key, len(RANDOM_EDITIONS))
        edition = RANDOM_EDITIONS[index]
    card = Card(
        list(Rank)[rank_index],
        list(Suit)[suit_index],
        enhancement=enhancement,
        edition=edition,
        seal=seal,
    )
    return card, replace(state, rng=rng)


SPECIAL_CHANCE = 0.003  # The Soul and Black Hole: chance per pack card
_SPECIAL = ("the_soul", "black_hole")


def _roll_special(
    state: RunState, key: str, pool_kind: str, no_repeat: set[str]
) -> tuple[str | None, RunState]:
    """The 0.3% rolls. The Soul replaces a Tarot (Arcana) or Spectral card; Black Hole a Planet
    (Celestial) or Spectral card. Returns the special's id, or None for an ordinary card."""
    specials = {"tarot": ("the_soul",), "spectral": _SPECIAL, "planet": ("black_hole",)}[pool_kind]
    for sid in specials:
        if sid in no_repeat:
            continue
        hit, rng = state.rng.draw_weighted(key, [1 - SPECIAL_CHANCE, SPECIAL_CHANCE])
        state = replace(state, rng=rng)
        if hit == 1:
            return sid, state
    return None, state


def _roll_choice(
    state: RunState, store: ContentStore, kind: str, taken: set[str]
) -> tuple[PackChoice, RunState]:
    key = stream_key("pack", ante=state.ante)
    showman = shop.passive_mods(state, store).showman
    no_repeat = set() if showman else taken  # Showman lets cards repeat within a pack
    if kind in ("arcana", "spectral"):
        # Uniform over the ordinary pool; The Soul and Black Hole are each a 0.3% roll per card
        # (wiki: The_Soul, Black_Hole). A choice whose effect is not written is shown, not pickable.
        choice_kind = "tarot" if kind == "arcana" else "spectral"
        chance = vouchers.spectral_replace_chance(state) if kind == "arcana" else 0.0
        if chance > 0:  # Omen Globe: this card may be a Spectral instead of a Tarot
            swap, rng = state.rng.draw_weighted(key, [1 - chance, chance])
            state = replace(state, rng=rng)
            if swap == 1:
                choice_kind = "spectral"
        item_id, state = _roll_special(state, key, choice_kind, no_repeat)
        if item_id is None:
            source = store.tarots if choice_kind == "tarot" else store.spectrals
            ids = [i for i in source if i not in _SPECIAL and i not in no_repeat] or [
                i for i in source if i not in _SPECIAL
            ]
            index, rng = state.rng.draw_index(key, len(ids))
            item_id, state = ids[index], replace(state, rng=rng)
        _, targets = consumables.target_bounds(store, item_id)
        choice = PackChoice(
            choice_kind,
            item_id,
            "hand" if targets else "none",
            targets,
            implemented=consumables.implemented(store, item_id),
        )
        return choice, state
    if kind == "celestial":
        item_id, state = _roll_special(state, key, "planet", no_repeat)
        if item_id is not None:  # Black Hole is a Spectral card, used at once like the others
            return PackChoice("spectral", item_id, "none", 0), state
        ids = [pid for pid in store.planets if planet_unlocked(state, store.planets[pid])]
        ids = [i for i in ids if i not in no_repeat] or ids
        index, rng = state.rng.draw_index(key, len(ids))
        return PackChoice("planet", ids[index], "none", 0), replace(state, rng=rng)
    if kind == "buffoon":
        rarity_index, rng = state.rng.draw_weighted(key, shop.rarity_weights(store))
        # Showman lifts the "already owned or offered" rule for jokers in packs too.
        excluded = set() if shop.passive_mods(state, store).showman else taken | _owned(state)
        pool = shop.joker_pool(
            store, shop.RARITIES[rarity_index], excluded, extinct=state.gros_michel_extinct
        )
        if pool:
            index, rng = rng.draw_index(key, len(pool))
            jid = pool[index]
        else:
            jid = "joker"
        implemented = shop.joker_implemented(store, jid)
        state = replace(state, rng=rng)
        edition, stickers, state = modifiers.roll_joker(state, store, key, jid)
        choice = PackChoice(
            "joker", jid, "none", 0, implemented=implemented, edition=edition, stickers=stickers
        )
        return choice, state
    # standard: a random playing card, added to the run's deck when taken
    card, state = _roll_playing_card(state, store, key)
    return PackChoice("playing_card", "playing_card", "none", 0, card=card), state


def _owned(state: RunState) -> set[str]:
    return {joker.id for joker in state.jokers}


def open_pack(state: RunState, store: ContentStore, slot: int) -> RunState:
    """Pay for the pack in `slot`, roll its choices, and set RunState.pack. The slot empties."""
    shop_state = shop.require_shop(state)
    if not 0 <= slot < len(shop_state.offers) or shop_state.offers[slot] is None:
        raise ValueError(f"no offer in slot {slot}")
    offer = shop_state.offers[slot]
    if offer is None:
        raise RuntimeError("invariant: offer is None")
    if offer.kind != "pack":
        raise ValueError(f"slot {slot} is not a booster pack")
    price = shop.offer_price(state, offer, store)
    if not shop.can_pay(state, price, store):
        raise ValueError(f"{offer.item_id} costs ${price}, you have ${state.money}")
    pack_def = store.packs[offer.item_id]
    paid = replace(state, money=state.money - price)

    choices: list[PackChoice] = []
    # Jokers on screen (in the shop, or already taken from this pack) are not drawn again.
    taken: set[str] = {o.item_id for o in shop_state.offers if o is not None and o.kind == "joker"}
    if shop.passive_mods(paid, store).showman:
        taken = set()  # Showman: a pack may show a joker that is already on screen
    for _ in range(pack_def.shown):
        choice, paid = _roll_choice(paid, store, pack_def.kind, taken)
        if choice.kind != "playing_card":  # no repeats inside a pack (Showman lifts this above)
            taken.add(choice.item_id)
        choices.append(choice)
    # Telescope: a Celestial pack always holds the planet of the most played hand.
    planet = vouchers.telescope_planet(paid, store) if pack_def.kind == "celestial" else None
    if planet is not None and choices and not any(c.item_id == planet for c in choices):
        choices[0] = PackChoice("planet", planet, "none", 0)
    hand: tuple[Card, ...] = ()
    if pack_def.kind in ("arcana", "spectral") and paid.deck_cards:
        # The cards the tarots and spectrals act on: hand-size random cards of the run's deck.
        size = paid.rules.hand_size + shop.passive_mods(paid, store).hand_size
        key = stream_key("pack_hand", ante=paid.ante, shop=paid.shops_visited, slot=slot)
        shuffled, rng = Deck(paid.deck_cards).shuffled(paid.rng, key)
        hand = shuffled.cards[: max(0, size)]
        paid = replace(paid, rng=rng)
    pack = PackState(
        pack_id=pack_def.id,
        choices=tuple(choices),
        picks_remaining=pack_def.picks,
        return_phase=Phase.SHOP,
        hand=hand,
    )
    return replace(paid, shop=shop.with_slot_cleared(shop_state, slot), pack=pack)


def hand_view(state: RunState) -> RunState:
    """The state with the open pack's hand standing in as the round's hand, so the consumable
    code (which acts on round.hand) works on it. Used for one effect, then undone."""
    if state.pack is None:
        raise RuntimeError("invariant: state.pack is None")
    blind = BlindInfo(BlindKind.SMALL, state.ante, 0)
    stand_in = RoundState(
        blind=blind,
        deck=Deck(()),
        hand=state.pack.hand,
        discard_pile=(),
        hands_left=0,
        discards_left=0,
        chips_scored=0,
        hand_size=len(state.pack.hand),
    )
    return replace(state, round=stand_in)


def can_pick(state: RunState, choice: PackChoice) -> bool:
    """Whether this choice can be taken now without targets (and with room). Tarot and spectral
    choices with hand targets are taken through the engine's target options instead."""
    if not choice.implemented:
        return False
    if choice.kind in ("tarot", "spectral"):
        return choice.target_count == 0
    if choice.target_count > 0:
        return False
    if choice.kind == "joker":
        if choice.edition == NEGATIVE:  # takes no slot
            return True
        return joker_slots_used(state.jokers) < joker_slots_total(
            state.rules.joker_slots, state.jokers
        )
    return choice.kind in ("planet", "playing_card")


def pick_pack_item(
    state: RunState, store: ContentStore, choice: int, targets: tuple[int, ...]
) -> RunState:
    """Take PackChoice `choice`. Uses one pick. The pack closes when no picks are left."""
    pack = state.pack
    if pack is None:
        raise RuntimeError("invariant: pack is None")
    picked = pack.choices[choice]
    if picked.kind in ("tarot", "spectral"):
        view = hand_view(state) if state.round is None else state
        if not consumables.applicable(view, store, picked.item_id, targets):
            raise ValueError(f"cannot use {picked.item_id} on {targets} now")
        used = consumables.use_item(view, store, picked.item_id, targets)
        if state.round is None and used.round is not None:  # the cards the effect left
            pack = replace(pack, hand=used.round.hand)
            used = replace(used, round=None)
        new_state = used
    elif targets or not can_pick(state, picked):
        raise ValueError(f"cannot take {picked.item_id} from this pack now")
    elif picked.kind == "planet":
        new_state = apply_planet(state, store, picked.item_id)
    elif picked.kind == "joker":
        joker_impl = store.jokers[picked.item_id].impl
        if joker_impl is None:
            raise RuntimeError("invariant: joker_impl is None")
        joker = make_joker(joker_impl, edition=picked.edition, stickers=picked.stickers)
        new_state = replace(state, jokers=state.jokers + (joker,))
    elif picked.kind == "playing_card":
        if picked.card is None:
            raise RuntimeError("invariant: picked.card is None")
        new_state = replace(state, deck_cards=state.deck_cards + (picked.card,))
    else:  # pragma: no cover - can_pick accepts only planets, jokers and playing cards
        raise ValueError(f"unsupported pack choice {picked.kind!r}")

    picks_left = pack.picks_remaining - 1
    if picks_left == 0:
        return replace(new_state, pack=None)
    remaining = pack.choices[:choice] + pack.choices[choice + 1 :]
    return replace(new_state, pack=replace(pack, choices=remaining, picks_remaining=picks_left))


def skip_pack(state: RunState, store: ContentStore) -> RunState:
    """Close the pack without taking anything. Back to the shop."""
    if state.pack is None:
        raise ValueError("no pack is open")
    return replace(state, pack=None)
