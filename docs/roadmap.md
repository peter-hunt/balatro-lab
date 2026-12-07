# Roadmap: what is only outlined, and the order to build it

Status as of 2026-12-05, from the code and the checks: `make check` passes (ruff, mypy strict, pytest) and `balatro validate-content` reports 0 warnings. All 150 jokers, 22 tarots, 18 spectrals, 24 tags and every boss blind have code.

**Scope (decided 2026-12-05): the Balatro simulator comes first.** The ML side (RL environment, codec, encoder, `sim` policies, Gymnasium or numpy) is deferred. It is kept working as it is, not extended. Milestone M8 below is therefore parked. See [design.md](design.md) section 0. This file is the single plan of record for unbuilt features. Design rules and answered rulings stay in [design.md](design.md) (sections 13 and 17), open wiki divergences in [mechanism_questions.md](mechanism_questions.md), and shop, tag, boss and voucher detail in their own docs.

## 1. What is built, and what is only outlined

| Area | Built | Only outlined (where it stops) |
|---|---|---|
| Hands, scoring, one-blind play | Hand evaluation, scoring pipeline, play and discard | Held-in-hand stage is wired (scoring stage 4) |
| Blinds | Small and big skip, boss drawn per ante, boss rerolls, 23 regular boss rules and Amber Acorn, Crimson Heart, Violet Vessel (`bosses.py`) | None (Verdant Leaf and Cerulean Bell added 2026-12-06) |
| Economy | Blind reward, unused hands, Gold card pay, interest, Rental and Perishable (`economy.py`, `stickers.py`) | None (checked 2026-12-05: interest caps, To the Moon, Golden Joker and Rocket have code) |
| Shop | Slots, rerolls, buy and sell, prices, discounts | Illusion seals are not drawn on purpose (wiki: bugged in 1.0.1o, Q33). Editions, Overstock Plus and playing-card offers are built |
| Packs | Open, pick planets, jokers, tarots, spectrals and playing cards (with hand targets during a blind), skip, mega packs | Hand-card picks in the shop are impossible by the wiki (the shop has no hand). The Soul and Black Hole are 0.3% per card; no repeats inside a pack without Showman |
| Consumables | Planets, planet unlock gate, all 22 tarots and all 18 spectrals (IMPLEMENTED_TAROTS and IMPLEMENTED_SPECTRALS), `UseConsumable` with hand targets, targeted pack picks | None |
| Jokers | All 150 have a class (`JOKER_CLASSES`), and every `jokers.yaml` entry is `implemented` | Known partial behaviour only: the divergence table in [mechanism_questions.md](mechanism_questions.md) |
| Tags | All 24 apply (`tags.IMPLEMENTED_EFFECTS`) | None |
| Vouchers | All non-upgraded vouchers, Director's Cut and Retcon boss rerolls, shop discounts and weights, Illusion and Magic Trick in the shop | None. Upgraded vouchers unlock through `unlocks.py` and the profile file (Q34) |
| Decks | Rule changes, Abandoned, Checkered, Erratic, Plasma, Green, Ghost (spectrals and starting Hex), Anaglyph | Challenge decks are out of scope |
| Stakes | Red, Blue, Green, Purple effects; sticker rules | Sticker rules checked end to end 2026-12-05. Stake and deck unlocks are not tracked |
| Simulation and RL | `balatro-ml sim` with `first`, `random` and `greedy` policies; multi-ante stats; RL env, codec and encoder | **Deferred (scope).** Run save and resume is a simulator feature and stays open |
| Seals | Gold, Red, Purple (a Tarot per sealed card discarded) and Blue (a Planet of the round's last hand per Blue card held when the round is won, 2026-12-05) | None |

Two cleanups, both done: the `planet.level_up` warnings are gone (the validator is at 0), and the docs were brought in line with the code on 2026-12-05. [mechanism_questions.md](mechanism_questions.md) now holds only open divergences and deferred items (answered rulings moved to design.md section 17), because the old version restated wiki rules and went stale.

## 2. Order to implement

The order follows dependencies. Items in the same milestone are independent of each other and could go in parallel sessions.

### M0. Correct the docs (small, do first)

- Done (docs pass, 2026-12-04): stale statements in `README.md`, `docs/shop.md`, `docs/design.md`, and `docs/roadmap.md` corrected against the code.
- Done: the `planet.level_up` keys are registered as implemented (86 warnings left, all real gaps).
- Exit: `validate-content` warnings show only the real gaps.

### M1. Consumables: tarots, spectrals, and targeted picks

**Status (2026-12-04): done, except the joker-dependent effects (step 8).** `UseConsumable` is enumerated in play and in the shop (targetless items only, since the shop has no hand), targeted pack picks work, and `legal_actions` now takes the content store (it defaults to the bundled content). Rules and decisions are in `consumables.py`. Open: whether a hand-targeting tarot can be used from the shop in the real game (the engine says no, since the shop has no hand; check in game).

Why first: it unlocks every pack, the shop's tarot and spectral slots, and Observatory and Black Hole. It needs no joker work.

1. Enumerate `UseConsumable(slot, targets)` in `legal_actions`, with target counts from each item's pool.
2. Enumerate `PickPackItem` with targets, using the `PackChoice.target_pool` already defined.
3. Enhancement tarots (Magician, Empress, Hierophant, Chariot, Lovers, ...): card state changes (`enhancement`), all on the hand.
4. Suit and rank tarots, `convert_left_to_right`, `increase_rank`, `destroy_cards`.
5. Creation tarots and planets (`create_planets`, `create_tarots`, `recreate_last_tarot_or_planet`, High Priestess and The Fool), with the consumable-slot and planet-gate rules.
6. Money tarots (`double_money`, `jokers_sell_value_money`) and `random_joker_edition` (needs M4 for jokers; defer that one).
7. Spectrals that only touch cards and seals: `add_gold_seal`, `add_red_seal`, `add_blue_seal`, `add_purple_seal`, the convert-hand spectrals, destroy-and-add spectrals, `copy_selected_card`, `upgrade_all_hands_one_level` (Black Hole).
8. Spectrals that need jokers (`copy_random_joker_destroy_others`, `add_negative_to_random_joker`, `add_polychrome_to_random_joker_destroy_others`, `create_legendary_joker`, `ankh`, `hex`) wait for M4.
9. Open questions to settle first: Purple seal count (mechanism Q20), and the chances in data (mechanism Q26, Q28).

Exit: a seeded run can open a tarot pack, pick a card, and see the effect; `UseConsumable` is in `legal_actions`; tests per effect.

### M2. Boss blind effects

**Status (2026-12-06): all boss blinds done** (Verdant Leaf and Cerulean Bell were added on 2026-12-06). Rules are in `bosses.py`; the engine calls them at deal, play, discard, blind start and in `legal_actions`. Decisions where the wiki is silent: The Serpent draws the larger of 3 and the normal refill; face-down cards score normally (the wiki does not say); The Flint halves the current chips and mult at every level, not only the base; The Hook discards before the refill and not as discards; Pillar tracks cards by value, so identical copies share the debuff. Plays the blind forbids (The Psychic with a hand that is not 5 cards, The Eye's repeats, The Mouth's other types) are legal but void: they score nothing and use the hand, as the wiki describes. This keeps every round playable.

Why here: a single ante is not faithful without them, and they touch the same draw and discard paths the joker hooks will use.

1. Add a debuff flag on `Card` (or derive it per round) and apply it on draw: Club, Goad, Window, Head, Plant (face), Pillar (played earlier this ante).
2. Draw-time effects: The House, The Wheel, The Mark (face down), The Fish, The Serpent, The Hook (discard after play).
3. Hand and play rules in `legal_actions`: The Psychic (exactly 5), The Mouth (one hand type), The Needle (one hand), The Eye (no repeat type), Cerulean Bell (one card always selected).
4. Score and money: The Flint (halve), The Ox (money to $0 on most played hand), The Tooth ($1 per card), The Arm (lower level), The Water (0 discards), The Manacle (hand size -1).
5. Showdown: Amber Acorn, Verdant Leaf, Crimson Heart, Violet Vessel and The Wall target numbers are set; only the rules are left.
6. Exit: `apply_boss_on_draw` no longer raises; each boss has a test; `boss_blinds.md` status updated.

### M3. Joker infrastructure

**Status (done, with the gaps listed below).** Nothing here changes a joker's number. It makes the hooks the other 148 jokers need.

1. Done: `JokerInstance` (frozen) is what `RunState.jokers` holds. It carries the content id, edition, stickers, Perishable rounds, a scaling `counter`, and a `sell_bonus`. Hooks request changes with `Effect.counter` and `Effect.sell`, and the engine applies them after the stage (`jokers.apply_updates`). Sell price is the usual half-price plus `sell_bonus`. Gap: nothing grows `sell_bonus` yet (Egg, Gift Card are M4).
2. Done: on-played, per-card, held, independent (`score_hand`), discard (`on_discard`, once per discard action, in `engine._discard`), blind select (`on_blind_select`, in `_select_blind`, not on skip), and round end (`on_round_end`, last economy stage). Gap: round-end jokers run after interest, so interest does not include their money. Confirm against the game.
3. Done: retriggers for scoring cards (`JokerBase.retriggers`), and held-card retriggers (`held_retriggers`, for Mime). Gap: the retrigger counting for Hack, Dusk, Seltzer and the rest is M4's work.
4. Done: `bind_jokers` resolves Blueprint (`copies = "right"`) and Brainstorm (`copies = "leftmost"`). Copies take the source's current state and the copier's edition, no stickers. The cycle guard leaves a loop inert, debuffed and uncopyable sources are not copied (`copyable` in `jokers.yaml`). Brainstorm follows the current order: a move changes the copy at once, and the order cannot change during one hand's scoring (decided 2026-12-05).
5. Done: a joker's Foil, Holographic and Polychrome bonuses (`score_hand`, after its own effect), the Negative slot rule, and Perishable debuff. Rental is unchanged.
6. Done: `tests/test_joker_infra.py` runs a test joker (`Probe`) whose numbers are `params` from data (`jokers.yaml`, now loaded as a mapping of numbers) through every stage, and checks copiers, state changes and debuff. Crimson Heart now disables a joker by marking it, so slot numbers stay the same.

Two M3 items are also in place from earlier work: the stage order in design.md section 12, and retriggers from seals.

### M4. Joker families, in this order

**Status (2026-12-05): done.** All 150 jokers are implemented. Families are in `joker_classes/` (`flat_jokers.py` for 1 and the passive rules, `hand_type_jokers.py` for 2, `per_card_jokers.py` for 3 and 4), `round_end_jokers.py` (5 and 6), `scaling_jokers.py` (7 and 8), `destruction_jokers.py` (9), `random_jokers.py` (10 and card changes) and `special_jokers.py` (Diet Cola, Luchador, Chicot, Yorick, Canio, Cartomancer, Satellite, Astronomer, Perkeo, Baseball Card). Known gaps are the divergence table (D2, D3, D6, D8, D10, D11) and the passive flags that the shop must still read (Credit Card's floor, Showman's duplicate rule; Q59).

Each family is a category class plus YAML parameters (design.md section 9, "categories with parameters"). Value is per family, not per joker.

1. Flat bonuses: Joker, Jolly/Zany/Mad/Crazy/Droll families, Half Joker, Stencil (self-counting), Abstract, Banner, Mystic Summit, and the plain chip and mult jokers.
2. Hand-type bonuses: the Sly/Wily/Clever/Devious/Crafty families, Four Fingers, Shortcut, Smeared, Splash, Pareidolia (global flag).
3. Per-card jokers: suit and rank bonuses (Greedy, Lusty, Wrathful, Gluttonous, Fibonacci, Scary Face, Even Steven, Odd Todd, Walkie Talkie, Triboulet, and so on). Wild cards count as every suit (mechanism answers).
4. Held-in-hand: Raised Fist, Baron, Shoot the Moon, Reserved Parking, Blackboard.
5. Discard and round end: Faceless, Trading Card, Burnt, Mail-In Rebate, To Do List, Egg, Gift Card, Golden Joker, Rocket.
6. Retriggers: Hack, Dusk, Seltzer, Sock and Buskin, Hanging Chad, Mime, Acrobat (X3 on final hand).
7. Copiers: Blueprint and Brainstorm, then the copy-by-rule jokers.
8. Scaling state: Ride the Bus, Green Joker, Hologram, Vampire, Obelisk, Lucky Cat, Campfire (resets on boss), Yorick, Ramen (floors at X1), Hiker (permanent card bonus, needs a card field), Invisible Joker.
9. Destruction and creation: Madness, Ceremonial Dagger, Riff-Raff (Cavendish flag), Certificate, DNA, Marble Joker, Cartomancer, 8 Ball, Vagabond.
10. Probability: 1 in N effects on the `effect` stream, with Oops! All 6s applied to every listed chance.
11. Deck and card changes: Midas Mask (permanence open), Hanging Chad, Splash interactions.

Exit per family: every listed joker has `impl` set and `status: implemented`, and the loader warning count falls.

Joker rulings are in design.md section 13; the engine's choices where the wiki is silent are in design.md section 17, and the open divergences are in `mechanism_questions.md`.

### M5. Shop and pack completeness

**Status (2026-12-06): done, with deferrals** (`tests/test_shop_packs_m5.py`). Shop editions are rolled from the wiki odds; Standard packs offer playing cards; Overstock Plus refills random slots; weights kept at 9.6 and 32 (Q31). Illusion seals are deferred (Q33). Odds inside pack pools stay uniform (Q30). Upgraded vouchers stay out of the shop (Q34). Edition odds are not yet in `shop.yaml`.

1. Editions in shop offers (the base chance per edition is missing from `shop.yaml`; needs data first).
2. Playing-card packs (`kind: playing_card`), with Aura deferred to this step.
3. Overstock Plus refill on purchase.
4. Illusion seals (intended behaviour not decided).
5. Pack pool chances and tarot/planet weights (mechanism Q26; shop.md section 8 weight conflict, 9.6 vs 2x).
6. Upgraded vouchers: decide whether the run assumes a fresh profile (current) or a profile flag.

### M6. Tags

**Status (2026-12-06): done** (`tests/test_tags_m6.py`). All 24 tags are applied. Top-up applies on gain, as its text says. Pack tags add a free pack offer to the next shop. Uncommon and rare joker tags apply once an eligible joker is in the shop pool. Decisions are in `tags.md`.

Tags depend on M4 (free jokers and editions need joker classes to exist) and M5 (shop and pack tags).

1. Pack and shop tags first: Coupon, D6, Top-up, Orbital, Voucher, the mega-pack tags, the spectral pack tag.
2. Free joker and free edition joker tags after the joker families they can offer exist. Tags are only offered when they can be applied, or the shop must reject them clearly.

### M7. Vouchers and decks

**Status (2026-12-05): done with gaps** (`tests/test_vouchers_m7.py`, `tests/test_mech_vouchers_bosses.py`). Implemented: Seed Money, Money Tree, Telescope, Observatory, Omen Globe, Hone, Glow Up, Hieroglyph, Illusion, Magic Trick, Liquidation, Blank; the Ghost (with its starting Hex) and Anaglyph decks; stakes Black, Orange and Gold checked in the shop. Not done: stake and voucher unlock tracking (Q29, Q34, Q65), so Petroglyph and the other upgraded vouchers are refused at purchase; Hieroglyph stops at ante 1 (D7).

1. Vouchers with ongoing effects: Seed Money and Money Tree (interest cap $10 and $20), Telescope and Observatory (planet picks), Omen Globe, Hone and Glow Up (edition odds), Hieroglyph and Petroglyph (ante and rounds), Illusion.
2. Ghost deck: spectrals in the shop.
3. Anaglyph deck: double tags after M6.
4. Verify Black, Orange and Gold stake stickers end to end in the shop.

### M8. Simulation and RL environment (deferred)

**Parked by the 2026-12-05 scope decision: simulator first.** Do not extend this. The notes below record what exists.

**Status (2026-12-06): steps 1 to 3 done, step 4 partly done.** `balatro-ml sim --policy greedy` and `--json` exist, with multi-ante stats. Greedy over 100 seeds: no wins, mean ante 1.56, max 4; it ignores jokers, so these are not strategy results. The RL env (`src/balatro/rl/env.py`) has a 105-float encoder and a codec of 2545 indices for hands up to 8 cards. Gymnasium and numpy are not installed; the env subclasses Gymnasium's base class only when importable. The learned policy is not built (no ML dependency). Tests: `tests/rl/`.

Start only once the one-ante engine is faithful (after M2). Earlier results are not meaningful, as the README says.

1. Greedy policy in `sim`, and blind skip in the policy.
2. Multi-ante sim runs with a stop rule, and stats per ante.
3. Gymnasium wrapper: observation encoder (separate from the engine), action codec with a fixed index table, action mask from `legal_actions`.
4. Baselines: random, greedy, then a learned policy. Keep policy randomness separate from game streams (design.md section 6).

### Ongoing

- Rulings the owner makes move into `design.md` section 13, so there is one source for each. `mechanism_questions.md` keeps only what is still open (divergences, deferred items). Rulings where the wiki is silent live in section 17. Before relying on a rule, read its wiki page.
- Fix the divergence table (D1 to D12). All divergences are fixed.
- Content values stay checked against the wiki as each family lands (`wiki_review.md`).

## 3. Suggested next sessions

1. Blue Seal (D1): the one seal with no code. Small and testable.
2. The divergence table in [mechanism_questions.md](mechanism_questions.md): D2 (Erosion's deck size), D3 (To Do List), D6 (Gift Card and consumables), D8 (Matador needs a scoring debuffed card), D10 (Diet Cola copies), then the rest.
3. Pack pool odds for The Soul and Black Hole (D9), once the owner settles the other pool chances.
4. Run save and resume.

## 4. Open decisions

Decided 2026-12-05: Purple seal gives one Tarot per sealed card discarded (was Q20); simulator before ML; Python 3.11 or newer.

| Decision | Needed by |
|---|---|
| Chances inside pack pools and consumables, including The Soul and Black Hole (Q26, Q28, D9) | pack work |
| Shop edition odds in `shop.yaml` (the code rolls from the wiki odds in `modifiers.py`) | data tidy |
| Upgraded vouchers and stake sticker unlocks: fresh profile or tracked progress (Q29, Q34) | unlocks |
| Hieroglyph to ante 0 (D7), which needs blind targets for ante 0 | vouchers |
| Run save and resume | simulator |
