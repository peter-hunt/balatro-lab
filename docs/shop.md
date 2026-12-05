# Shop reference

One place for everything the shop needs: what it offers, how items are chosen, what they cost, and what the engine still has to build. Companion to [design.md](design.md) (the `SHOP` phase) and [mechanism_questions.md](mechanism_questions.md) (open question 26 and 28).

Sources:

- **Wiki**: balatrowiki.org, pages *The Shop*, *Booster Packs*, *Jokers* and *Vouchers*, wikitext checked 2026-12-03. Values as of game version 1.0.0n to 1.0.1o, per the pages.
- **Local data**: `src/balatro/data/jokers.yaml`, `editions.yaml`, `stickers.yaml`, `rules.yaml`, `shop.yaml`, `packs.yaml` and `vouchers.yaml`.

Where the wiki and local data agree, this file says so. Where a value is not in local data yet, it is marked **not in data**. Nothing here changes a data file.

## 1. Shop layout

Each visit to the shop (after a Small Blind, a Big Blind or a Boss Blind) offers:

| Slot group | Default count | Source | Restock |
|---|---|---|---|
| Random cards | 2 | Weighted draw, section 2 | Reroll, or entering a new shop |
| Booster packs | 2 | Weighted draw, section 6 | Entering a new shop only (not reroll) |
| Voucher | 1 | Random unpurchased voucher, section 5 | After defeating the Boss Blind |

- **Overstock** raises random cards to 3. **Overstock Plus** raises them to 4, and restocks empty slots when bought.
- **The first shop of a run** always includes one Normal Buffoon Pack in the pack slots (not in a Jokerless run).
- If every voucher is bought (or given by the Voucher tag), only Blank can appear.

## 2. Random card slots

Default weights for each random card:

| Kind | Weight | Chance |
|---|---|---|
| Joker | 20 | 71.4% |
| Tarot | 4 | 14.3% |
| Planet | 4 | 14.3% |

Weight-changing vouchers and decks:

| Source | Effect |
|---|---|
| Magic Trick | Playing cards join the pool at weight 4. |
| Illusion (upgrade of Magic Trick) | Shop playing cards may have an enhancement and/or an edition. Not affected by Hone or Glow Up. Seals are bugged in 1.0.1o and cannot appear in the shop. |
| Tarot Merchant / Tarot Tycoon | Tarot appears 2x / 4x as often. Weight 9.6 / 32. |
| Planet Merchant / Planet Tycoon | Planet appears 2x / 4x as often. Weight 9.6 / 32. |
| Ghost deck | Spectral cards join the pool at weight 2. |

**Joker rarity** (applies to every Joker generated in the shop, and to Buffoon Packs and Tags):

| Rarity | Chance | Local count (`jokers.yaml`) | Shop price (local) |
|---|---|---|---|
| Common | 70% | 61 | $1 to $6 |
| Uncommon | 25% | 64 | $4 to $8 |
| Rare | 5% | 20 | $7 to $10 |
| Legendary | only via The Soul | 5 | not sold (price null) |

Every local `cost` falls in the ranges above, so the price data and the wiki agree. The Legendary count is 5 because Legendary jokers have a null price, not because they can be bought.

Shop-only joker modifiers:

- **Editions**: Hone makes Foil, Holographic and Polychrome more likely (2x). Glow Up makes them 4x. The wiki notes Polychrome on jokers is 3x / 7x in practice. Negative appears at about 0.3%. The odds are wiki values (Appearance rates > Jokers, revision of 9 October 2026), held as constants in `modifiers.py` and not in `shop.yaml`. Base is the remainder. Hone and Glow Up change the rates (also in `modifiers.py`).
- **Stickers** (stakes only): Black Stake offers Eternal, Orange offers Perishable, Gold offers Rental. See `stickers.yaml`.
- **Exhausted rarities**: if every joker of a rarity is already on screen, later jokers of that rarity become a plain Joker. Uncommon is never replaced, because of Showman.
- Consumables are never shown with an edition in the shop.

## 3. Reroll

| Rule | Value |
|---|---|
| Starting cost | $5 |
| Increase per reroll | +$1 |
| Reset | Back to $5 on entering a new shop |
| Reroll Surplus | Rerolls cost $2 less (start $3) |
| Reroll Glut | Rerolls cost $2 less again (start $1) |
| Chaos the Clown | First reroll in each shop is free |
| D6 Tag | Next shop starts at $0 |
| Limit | Unlimited |

A reroll replaces **only** the random card slots. Booster packs and the voucher stay. Flash Card scales on each reroll.

## 4. Pricing

Formula (wiki, `Card:set_cost()`):

```
buy_cost   = round_half_down((base_cost + edition_cost + inflation) * discount), minimum $1
sell_value = max(1, floor(buy_cost / 2)), plus any extra from Egg or Gift Card
```

Discounts: Clearance Sale 0.75, Liquidation 0.5. Both also lower voucher prices (`data/vouchers.yaml` notes).

### Base costs

| Item | Base cost |
|---|---|
| Joker, Common / Uncommon / Rare | $1 to $6 / $4 to $8 / $7 to $10 (per joker, `jokers.yaml`) |
| Joker, Legendary | $20 in code, not sold |
| Playing card | $1 |
| Tarot, Planet | $3 |
| Spectral | $4 |
| Booster pack, Normal / Jumbo / Mega | $4 / $6 / $8 |
| Voucher | $10 |

### Edition costs (added before discounts)

| Edition | On a joker (`cost_joker`) | On a playing card (`cost_card`) | On a consumable |
|---|---|---|---|
| Foil | +$2 | +$2 | not used |
| Holographic | +$3 | +$3 | not used |
| Polychrome | +$5 | +$5 | not used |
| Negative | +$5 | not used | +$5 |

These are the values in `editions.yaml`. The wiki's full edition-cost table was not captured, so these are **not verified**.

### Special cases

| Source | Effect on the shop |
|---|---|
| Astronomer | Planets and Celestial Packs cost $0. |
| Coupon Tag | Every non-voucher item in the next shop costs $0. |
| Rental sticker | That joker costs $1. |
| Inflation challenge | +$1 per purchase, before discounts. |
| Tutorial first shop | Booster packs +$3. Not used in normal play. |

Egg and Gift Card add sell value after everything else, and ignore discounts.

## 5. Vouchers

Each voucher costs $10. There are 16 pairs (32 vouchers). A base voucher is available from the start. Its upgrade unlocks by a condition, and can only appear after its base has been bought. A voucher is never bought twice in one run. Each unpurchased voucher has the same chance to appear, and the same one can show again in later shops.

Exact text from `data/vouchers.yaml` (moved from `vouchers.json`):

| Base | Base effect | Upgraded | Upgraded effect | Unlock for upgrade |
|---|---|---|---|---|
| Overstock | +1 card slot in shop | Overstock Plus | +1 card slot in shop; restocks empty slots when bought | Spend $2500 at the shop in total |
| Clearance Sale | All cards and packs 25% off | Liquidation | All cards and packs 50% off; lowers sell value of your jokers; rounds half down | Redeem 10 voucher cards in one run |
| Hone | Foil, Holographic, Polychrome appear 2x as often | Glow Up | Appear 4x as often | Have 5 jokers with Foil, Holographic, Polychrome or Negative |
| Reroll Surplus | Rerolls cost $2 less | Reroll Glut | Rerolls cost an additional $2 less | Reroll the shop 100 times in total |
| Crystal Ball | +1 consumable slot | Omen Globe | Spectral cards may appear in Arcana Packs (20% per card) | Use 25 Tarot cards from packs in total |
| Telescope | Celestial Packs always contain your most played hand's Planet | Observatory | Planet cards in the consumable area give X1.5 Mult for their hand | Use 25 Planet cards from Celestial Packs in total |
| Grabber | +1 hand per round, permanently | Nacho Tong | +1 more hand per round | Play 2,500 cards in total |
| Wasteful | +1 discard per round, permanently | Recyclomancy | +1 more discard per round | Discard 2,500 cards in total |
| Tarot Merchant | Tarot 2x as frequent in shop | Tarot Tycoon | Tarot 4x as frequent | Buy 50 Tarots from the shop |
| Planet Merchant | Planet 2x as frequent in shop | Planet Tycoon | Planet 4x as frequent | Buy 50 Planets from the shop |
| Seed Money | Interest cap raised to $10 per round | Money Tree | Interest cap raised to $20 per round; no effect on Green Deck or Mad World | Max out interest for 10 rounds in a row |
| Blank | Does nothing | Antimatter | +1 joker slot | Redeem Blank 10 times in total |
| Magic Trick | Playing cards can be bought from the shop | Illusion | Shop playing cards may have an enhancement, edition and/or seal (seals bugged in 1.0.1o) | Buy 20 Playing cards from the shop |
| Hieroglyph | -1 Ante, -1 hand each round | Petroglyph | -1 Ante, -1 discard each round | Reach Ante 12 |
| Director's Cut | Reroll Boss Blind once per Ante, $10 per roll | Retcon | Reroll Boss Blind unlimited times, $10 per roll | Discover 25 Blinds |
| Paint Brush | +1 hand size | Palette | +1 hand size | Reduce hand size to 5 |

Notes on the table:

- Hieroglyph and Petroglyph lower each round's hands or discards (`RunState.rules`), and lower the ante by 1 when bought (section 10).
- Blank is a placeholder. It appears only when no other voucher is available, and Antimatter's joker slot is its only effect.
- Director's Cut and Retcon affect the boss blind, so they belong with blind selection, not the shop.

## 6. Booster packs

Each pack has a kind, a size and a pick rule. The contents follow the same rule for each size.

| Kind | Contents | Normal ($4) | Jumbo ($6) | Mega ($8) |
|---|---|---|---|---|
| Arcana | Tarot cards, used at once | 1 of 3 | 1 of 5 | 2 of 5 |
| Celestial | Planet cards, used at once | 1 of 3 | 1 of 5 | 2 of 5 |
| Standard | Playing cards added to the deck, with an enhancement, seal or edition | 1 of 3 | 1 of 5 | 2 of 5 |
| Buffoon | Joker cards | 1 of 2 | 1 of 4 | 2 of 4 |
| Spectral | Spectral cards, used at once | 1 of 2 | 1 of 4 | 2 of 4 |

"X of Y" means you take X items from the Y offered. Mega packs take two, so `picks_remaining` starts at 2. Packs always show the full Y, even when the wiki says "up to", and can contain duplicates.

Pack opening rules (wiki):

- Buying a pack opens it at once and leaves the shop.
- Arcana and Spectral packs deal a hand of cards equal to your hand size. Consumables can still be used while the pack is open.
- Skipping at any time closes the pack. Taking the last allowed pick also closes it.
- Skipping any pack scales Red Card, including skipping a Mega pack after one pick.
- Pack contents are set by the seed's consumable order. Two identical packs in one shop give the same results.
- Fragile challenge bans Standard packs. Jokerless challenge bans Buffoon packs.
- Softlock: if no cards are left in hand during an Arcana or Spectral pack, skip is greyed out and card-targeting consumables stop working.

Pack offer weights, by kind and size (wiki):

| Kind | Normal | Jumbo | Mega | Total | Chance per pack slot |
|---|---|---|---|---|---|
| Standard | 4 | 2 | 0.5 | 6.5 | 28.99% |
| Arcana | 4 | 2 | 0.5 | 6.5 | 28.99% |
| Celestial | 4 | 2 | 0.5 | 6.5 | 28.99% |
| Buffoon | 1.2 | 0.6 | 0.15 | 1.95 | 8.70% |
| Spectral | 0.6 | 0.3 | 0.07 | 0.97 | 4.33% |

The Chance column is the total weight over 22.42, rounded as the wiki gives it. Standard, Arcana and Celestial are equal, and each kind is about as likely as its total weight says. Buffoon Packs have a guaranteed Normal in the first shop, which the chance column does not include.

Spectral packs are always in the pool. The Ghost deck only adds spectral cards to the random slots.

## 7. What the code does

Implemented in `src/balatro/shop.py`, `packs.py`, `vouchers.py`, with data in `src/balatro/data/`:

| Feature | Where | Notes |
|---|---|---|
| Slot layout (2 random, 2 packs, 1 voucher; Overstock +1, Overstock Plus +1) | `shop.generate_shop`, `random_slot_count` | Random slots first, then packs, then the voucher. A bought slot is `None` until the next reroll or shop. |
| Random card odds | `shop.py`, `shop.yaml` | Joker 20, Tarot 4, Planet 4, Spectral 2 in Ghost. Tarot and Planet weights rise with the Merchant and Tycoon vouchers (9.6 and 32). |
| Joker rarity and pool | `shop.draw_joker`, `joker_pool` | 70 / 25 / 5 by rarity, then uniform. Excludes jokers already owned or on screen, and falls back to the plain Joker. |
| Prices | `shop.offer_price`, `sell_value` | Round half down, minimum $1. Clearance Sale 0.75 and Liquidation 0.5 apply to every shop price, sell values included. |
| Reroll | `shop.reroll`, `reroll_cost_base` | $5, +$1 per reroll, reset per shop. Surplus and Glut take $2 each off the start. Replaces random slots only. |
| Buying | `shop.buy`, `can_buy` | Joker (needs room and an implemented class), planet, tarot or spectral (needs a consumable slot), voucher. |
| Selling | `shop.sell_joker`, `sell_price`, `sell_value`, `sell_values` | Half the discounted shop price (edition and Rental included), rounded down, minimum $1, plus the sell bonus (Egg, Gift Card; not discounted). `sell_values` feeds the jokers' hooks (Swashbuckler, Ceremonial Dagger). `inspect joker` shows the steps. A Legendary sells for half of $20. |
| Booster packs | `packs.open_pack`, `pick_pack_item`, `skip_pack` | Opening pays and empties the slot. Picks come from `packs.yaml`. Mega packs take two picks. The first shop has a Normal Buffoon Pack in its first pack slot. Standard packs offer random playing cards, and a taken card joins the run's deck (`PickPackItem`, `deck_cards`). |
| Overstock Plus restock | `shop._restock_random` | After a random card is bought, every empty random card slot is refilled. Packs and the voucher are not refilled. |
| Planet picks | `consumables.apply_planet` | Raises the hand's level by its per-level chips and mult from `hands.yaml`. |
| Vouchers | `vouchers.purchase_voucher` | Owned base vouchers are not offered again (Blank can repeat). Rule changes apply on purchase. |

Starting vouchers from a deck are bought when the run starts, so their rule changes apply (for example the Magic deck's Crystal Ball adds a consumable slot).

Round-end money (blind reward, unused hands, Gold card pay, interest) is paid by the stages in `economy.py`, so money does grow with play. Not implemented, and why each is listed in section 8: tarots and spectrals that need jokers, Magic Trick playing cards in the shop itself, and shop and pack tags. A pack's tarot or spectral choice that needs hand cards cannot be picked in the shop, because the shop has no hand (section 8).

## 8. Still open

- **Pack pool chances (Q26):** the code draws pack contents uniformly from each pool. The wiki's Booster Packs page (revision of 10 November 2026) gives the kind and size weights and no per-card chances, so this stays a placeholder (Q30).
- **Consumable chances (Q28):** The Soul and Black Hole chances are not in data, so spectral packs draw them with the same uniform chance as every other spectral card.
- **Standard pack card odds (unverified):** a Standard pack card has an enhancement with 40%, a seal with 20% and an edition with 20% (`shop.yaml`, `pack_card_*_pct`). The enhancement and seal figures come from a fan guide, and the edition figure is the Shop page's Illusion number. The wiki gives no Standard pack numbers. The enhancement and seal choices are uniform, and so are the Foil, Holographic and Polychrome shares. Check in game (Q30).
- **Tarot and Planet weights (decided, Q31):** the wiki's Shop page gives the weights 9.6 (Merchant) and 32 (Tycoon), and describes them as "2X" and "4X" more frequent. Those multipliers do not match the weights against the base 4 (9.6 is 2.4x, 32 is 8x). The code uses the stated weights, 9.6 and 32. Check the frequency in game.
- **Hand-card tarots and spectrals from shop packs:** the engine offers no targeted pick while the shop is open, because the shop has no hand. The real game may let you pick from your deck or hand here. Check in game.
- **Overstock Plus restock (decided, Q32):** written. Buying a random card refills every empty random card slot (section 7).
- **Illusion seals (deferred, Q33):** the wiki says seals are bugged in 1.0.1o, so they are not drawn in the shop. The repo has no intended behaviour, so this is left as it is.
- **Upgraded vouchers (decided, Q34):** a fresh profile. The shop never offers them, and an upgraded voucher bought directly is refused, because unlock progress is not tracked and no profile flag exists. Keep this until a profile store is designed.
- **Jokers:** a fresh profile draws only jokers with `unlock: start` (105). Jokers whose class is not written are shown but cannot be bought or picked, so most shop jokers are not buyable yet.
- **Money:** blind reward, unused hands, Gold card pay and interest are paid at round end. Interest is capped at $5, $10 with Seed Money and $20 with Money Tree (section 10). Rerolls and sells are unit-tested but rarely reached in full runs.
- **Vouchers without effect:** Illusion, Magic Trick and Liquidation's sell-value cut (section 10). Director's Cut and Retcon work: they are read by `blinds.py` for boss rerolls.

## 9. M5 status (2026-12-05)

Done, with tests in `tests/test_shop_packs_m5.py`:

- Shop joker editions: drawn from the wiki odds in `modifiers.py`, priced with `cost_joker`. Hone and Glow Up apply.
- Standard packs: random playing cards, pickable. A taken card joins `deck_cards`. Odds are in `shop.yaml` (unverified, section 8).
- Overstock Plus: buying a random card refills the empty random slots.
- Aura: already implemented in `consumables.py` (`spectral.add_random_edition_to_card`, one target). Nothing new was needed.
- Tarot and Planet weights: 9.6 and 32, as the Shop page states (Q31).

Not done, deliberately:

- Pack pool chances (Q26): uniform, because the wiki gives no per-card chances.
- Edition odds as data in `shop.yaml`: the values stay in `modifiers.py`, since moving them needs a `roll_edition` signature change that `tests/test_modifiers.py` depends on. Follow-up.
- Illusion seals (Q33): no intended behaviour in the repo.
- Magic Trick playing cards in the shop (weight 4): not wired. The shop draws no playing cards yet.
- Upgraded vouchers: fresh profile kept (Q34).

## 10. M7 status: vouchers, decks and stakes (2026-12-05)

Tests: `tests/test_vouchers_m7.py`. Code: `vouchers.py`, `decks.py`, `economy.py`, `packs.py`, `scoring.py`, `engine.py`.

Vouchers (all 32 are in `data/vouchers.yaml`):

- Implemented, base and upgrade where the upgrade can be bought: Seed Money and Money Tree (interest cap $10 and $20, `vouchers.interest_cap`); Telescope (the Celestial pack's first choice is the planet of the most played hand; ties go to the higher hand; none before a hand is played); Observatory (X1.5 per planet card held for its hand, scoring stage 6); Omen Globe (each Arcana pack card is a Spectral with 20%); Hone and Glow Up (edition odds in `modifiers.py`, Glow Up supersedes Hone); Hieroglyph (-1 hand per round, -1 ante when bought, ante not below 1). Petroglyph's rule is written (-1 discard, -1 ante) but purchase is refused, since upgrade unlocks are not tracked.
- Not implemented, deliberately: Illusion and Magic Trick (the shop draws no playing cards in its own slots; Illusion's seals are open, Q33); Liquidation's sell-value cut (`shop.sell_value` is in shop.py, another milestone's file). Blank is a placeholder, as before.
- Already working before M7 and unchanged: Overstock, Overstock Plus, Clearance Sale, Liquidation's discount, Reroll Surplus and Glut, Tarot and Planet Merchant and Tycoon, Crystal Ball, Grabber, Nacho Tong, Wasteful, Recyclomancy, Antimatter, Paint Brush, Palette, Director's Cut, Retcon.

Decks:

- Ghost: Spectrals join the shop's random slots (`shop._card_weights`, weight 2). Not done: the starting Hex is not implemented (`consumables.implemented` is false), so a Ghost run starts with a Hex it cannot use. Spectrals in the shop include unimplemented ones, and `shop.can_buy` does not check that for consumables (existing behaviour).
- Anaglyph: a Double Tag after each Boss Blind (`decks.boss_defeated`, called in `engine._finish_round`). The Double Tag is held and copies the next tag gained (M6 mechanism).
- The deck loader no longer warns for any deck effect.

Stakes (verified in the shop with `tests/test_vouchers_m7.py`, 40 seeds): White offers no stickers; Black offers Eternal; Orange adds Perishable; Gold adds Rental. Offers with these stickers are generated, but no stickered joker has a code class yet, so none of them can be bought. Stake unlocks (Q29) are not implemented.
