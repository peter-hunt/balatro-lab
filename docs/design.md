# Design notes

Companion to the [README](../README.md). Covers the data-model decision, where game content lives, and the engine API outline. For what is built and what is next, read [roadmap.md](roadmap.md), which is the single status document; this file does not repeat it.

## 0. Tenets

1. **The Balatro simulator comes first.** The work is a faithful, deterministic, seedable game engine. The ML side (`src/balatro/rl/`, which also holds the `sim` policies and `balatro-ml`, and anything that needs numpy or Gymnasium) is deferred and kept apart: nothing outside `rl/` imports it (checked by `tests/test_layering.py`), and it has its own command and tests (`tests/rl/`). do not design, extend or optimise it for now, and do not let it shape engine decisions. It stays working and tested as it is. Decided 2026-12-05.
2. **The wiki is the source of truth for rules.** [balatrowiki.org](https://balatrowiki.org) says how the game works; docs here do not copy its text. Answered rulings are in sections 13 and 17 here. [mechanism_questions.md](mechanism_questions.md) lists only what is still open: wiki divergences and deferred items. To read a rule, run `scripts/wiki.sh <Page>`, which prints the live wikitext; recheck it after implementing a mechanic instead of trusting a local copy.
3. **Plain Python, few dependencies.** The engine needs PyYAML only. It targets Python 3.11 or newer (decided 2026-12-05, from 3.15.2), so use `TypeVar` and `from __future__ import annotations` rather than 3.12+ syntax (`def f[T]`, `type X = ...`). The syntax and the type checker (`mypy --python-version 3.11`) are checked; no 3.11 interpreter was available locally, so a run on 3.11 itself is unverified.
4. **Content is data.** Game content lives in YAML, behaviour in code (section 1 and 3).

## 1. Three kinds of data

| Kind | Examples | Lifetime | Representation |
|---|---|---|---|
| **Fixed rule enums** | `Suit`, `Rank`, `HandType` | Closed set defined by the rules | `enum.Enum` in `enums.py` |
| **Content records** | planet `mercury`, joker `joker`, blind `big_blind` | Loaded once from data, read-only | Typed records built from `data/*.yaml` |
| **Run state** | deck, hand, money, jokers held, phase | Changes every step, hot path for RL | Immutable `dataclass(frozen=True, slots=True)` |

Rule of thumb: if the set of values is fixed by the rules, use an enum. If it is an open list that grows with content, use a string id that references a record.

## 2. Data-class options

Run state should stay on the stdlib so the engine has no dependencies and stays fast for rollouts. The open question is content records.

| Option | Strengths | Weaknesses | Fit |
|---|---|---|---|
| **stdlib `dataclasses`** | Zero dependencies, fast, typed, `slots=True` | No runtime validation of YAML input (the loader does it) | Run state (recommended). Content is fine too if validation lives in the loader. |
| **pydantic v2** | Strong validation and error messages, easy TOML/JSON parsing | Extra dependency, slower construction, heavier than needed for hot paths | Content validation, if we want rich errors. Keep it out of run state. |
| **`petercliengine.datatype.DataType`** | Already yours. Typed `Variable`s with validators, loaders, `loads(dict)` / `dumps()`, `is_valid` | Lives in a local repo (`~/Documents/github/petercliengine`), needs Python 3.12+, pulls in its own `myjson`/`utils` modules, so it must be vendored or installed from a path/git source | Not used. Dataclasses were chosen (see decision below). |

Proposed split:

- **Run state:** stdlib frozen dataclasses.
- **Content records:** `DataType` subclasses from `petercliengine` if we are happy to depend on it. Otherwise frozen dataclasses with a hand-written `from_dict` in `content/loader.py`.
- Switching content backends should only touch `content/schema.py` and `content/loader.py`.

Decision needed: confirm the `petercliengine` dependency, or choose pydantic or stdlib for content.

## 3. Where content lives

All static game content is data under `src/balatro/data/`, one YAML file per category, read with PyYAML (the only runtime dependency). Loading uses a strict loader that rejects duplicate keys.

```
src/balatro/data/
  rules.yaml        starting values: hand size, hands/discards, slots, money, ante count
  hands.yaml        base chips/mult and per-level increments for each HandType
  planets.yaml      planet name -> hand it levels up
  tarots.yaml       tarot cards and their effect keys
  spectrals.yaml    spectral cards
  jokers.yaml       jokers: cost, rarity, effect key
  blinds.yaml       small, big, boss and showdown boss blinds: description, min ante, reward, effect key
  antes.yaml        required base chips per ante for White, Green and Purple stakes (antes 0 to 39)
  stakes.yaml       the eight stakes: name, game order, description, deck unlocked
  decks.yaml        the fifteen decks: starting rule changes, starting items, deck effect, unlock text
  enhancements.yaml card enhancements (Bonus, Mult, Glass, ...)
  editions.yaml     editions (Foil, Holographic, Polychrome, Negative)
  seals.yaml        seals (Gold, Red, Blue, Purple)
  vouchers.yaml     the 32 vouchers: base and upgraded pairs, unlock text, effect text
  shop.yaml        shop slot counts, odds and weights, reroll rule, fixed prices (one record)
  packs.yaml       the 15 booster packs: kind, size, price, shown, picks, offer weight
  tags.yaml         the 24 skip tags: name, description, min ante, effect key (applied by tags.py)
```

### Conventions

- **IDs:** `snake_case` strings, unique within their file, and stable. Display names are a separate field, so the id can stay fixed if a name changes.
- **References by id:** a record refers to another record by id, for example `planets.yaml` has `hand: pair`. Referencing the planet from `hands.yaml` would duplicate the link, so the link lives on one side only.
- **Behavior is code, data just names it:** an `effect` key (for example `"tarot.the_magician"`) selects a function in the effect registry. Data says what the card is; code says what it does.
- **Load-time validation:** `content/loader.py` checks that every reference resolves, every effect key exists in the registry, and ids are unique. Errors name the file and record.
- **Traceability:** each record carries a `source` or `note` field where the values came from. Several values in these files are from memory and need checking against the wiki.

### Example shape

```yaml
# planets.yaml: the key is the id, so it is never repeated inside the record
mercury: {name: Mercury, hand: pair}

# hands.yaml
pair: {name: Pair, base_chips: 10, base_mult: 2, level_chips: 15, level_mult: 1}
```

Note: the Royal Flush is treated as a Straight Flush variant, not a separate hand type.

### Runtime access

`content/registry.py` provides a `Registry[T]` per category and a `ContentStore` that holds all of them. Engine code receives the store (or only the registries it needs) rather than importing data files directly. This keeps the engine testable with a small fake content set.

## 4. Engine API outline

The engine is a set of pure functions over immutable state. No mutation, no hidden globals.

```python
new_run(seed: int, store: ContentStore, rules: RunRules | None = None) -> RunState
legal_actions(state: RunState) -> tuple[Action, ...]
step(state: RunState, store: ContentStore, action: Action) -> StepResult   # state, reward, done, info
```

Why pure: RL needs cheap copies for search and parallel rollouts, and a pure engine makes saved seeds replayable. Cost: frozen dataclasses copy on every change. Measure before optimizing.

### Randomness

All randomness comes from named streams derived from `(seed, stream_name, counter)`. Examples: `"shuffle"`, `"shop"`, `"boss"`. The RNG state lives inside `RunState`, so `step` stays pure. Named streams mean that a change in one area (say, shop generation) does not reshuffle the deck.

### Phases

`BLIND_SELECT` -> `PLAYING` -> (`SHOP` | `LOST`), and `WON` after the final ante. `legal_actions` depends on the phase.

### Actions

`PlayCards(indices)`, `Discard(indices)`, `SelectBlind(skip)`, `BuyOffer(slot)`, `Reroll`, `LeaveShop`, `SellJoker(slot)`, `UseConsumable(slot, targets)`.

Indices refer to positions in the current hand. Targets refer to hand positions too, for tarots that act on selected cards. The CLI counts every position and slot from 1 (hand positions, shop slots, pack choices, joker and consumable slots, and `do <n>`). The engine stays 0-based and converts in `session._index`; zero or a negative number is an error, never a wrap-around.

### Scoring pipeline

Implemented in `scoring.py`. A running tally of chips and mult, updated in order:

1. Start from the hand's level: base chips and base mult.
2. For each scoring card, left to right in played order: add its chips, then its enhancement, then its edition.
3. Jokers, in slot order, after the cards. Each joker's `on_hand_played` receives the played hand and the scoring cards, and returns an `Effect`.
4. `total = floor(chips * mult)`.

An `Effect` applies as `chips += effect.chips`, then `mult = (mult + effect.mult) * effect.x_mult`.

Held-in-hand effects (Steel cards and similar) are partly wired. Discard and round-end joker hooks are not wired into the pipeline yet; the round-end economy stages (section 14) are.

## 5. Actions, selections and ordering

**Decided:** stdlib dataclasses for content records and run state. `petercliengine.DataType` is not used.

### Positions, atomic selections

- Hand, jokers and consumables are referenced by **position** at the moment the action is generated. Every step returns a new state, so positions are re-derived each decision. A stale action is rejected by `step()`.
- Each action carries its **whole selection**: `PlayCards((0, 2, 4))`, `UseConsumable(slot, targets)`, `PickPackItem(choice, targets)`. The engine never holds a half-made choice, so `legal_actions()` is exactly the set of complete decisions.
- Selections are canonical (sorted, unique, within bounds), so `(2, 0)` and `(0, 2)` are the same action.
- Size of the action set, for a hand of 8: choosing 1 to 5 cards gives C(8,1)+…+C(8,5) = 8+28+56+70+56 = **218** play actions, the same for discard. Small enough to enumerate.

### Variable length vs fixed RL input

The engine keeps variable-length tuples. The RL layer maps actions to a fixed index table, built from the maximum hand size and slot counts, and produces the mask from `legal_actions()`. The codec lives in the environment layer, not the engine.

Alternative if the atomic action set gets too large (for example after many targeting options): split into sub-decisions with a `Phase.TARGETING` that carries a partial selection. Not needed now.

### Reordering and trigger order

- `MoveJoker(src, dst)` is remove-then-insert, not a swap.
- Scoring is **sequential**, not staged. Each scoring card applies its chips, then its enhancement, then its edition, left to right. Then jokers apply in slot order. Each effect updates the running chips and mult at that moment. Order matters for multiplicative effects, so card order and joker order both change the score. Confirm the copy targets (Blueprint, Brainstorm) against the wiki.
- Consumables: `MoveConsumable` is mostly cosmetic. Keep it for UI parity and add functional meaning only if a content effect needs it.
- Allowed phases for reordering are a rule (`RunRules`), not hard-coded. Default: any non-terminal phase.

### Booster packs

- `OpenPack(slot)` in `SHOP` pays, rolls the pack's choices and sets `RunState.pack` (a `PackState`). While it is set, `legal_actions()` returns only `PickPackItem` and `SkipPack`.
- A choice carries `implemented`. It is False for playing-card choices (not written yet) and for tarots and spectrals whose effect needs jokers. Tarot and spectral choices that need hand cards are taken with `PickPackItem(choice, targets)`, and the engine offers each valid selection (`consumables.target_options`). The shop has no hand, so those choices have no legal pick there. `packs.can_pick` also checks that a joker has room. Joker choices are implemented only when the joker class exists.
- `PickPackItem(choice, targets)` is atomic: the choice and its targets come together. A `PackChoice` declares its `target_pool` (`none` | `hand` | `jokers` | `consumables`) and `target_count`, so the same validation serves packs and direct tarot use.
- `picks_remaining` covers mega packs. When it reaches 0 or the player takes `SkipPack`, the state returns to `return_phase`.
- Size check: 3 choices with a 2-of-8 target selection = 3 × 28 = 84 actions. Fine.

### Jokers that change hand detection

Hand detection takes `EvalRules`, built from the owned jokers before evaluation:

```
rules = EvalRules()
for j in jokers:                       # slot order
    rules = j.modify_eval_rules(rules)  # Four Fingers, Shortcut, Smeared
evaluate(played, rules)
```

- **Four Fingers:** `min_straight_len = min_flush_len = 4`. Under Four Fingers the fifth card does not score unless something like Splash says so, so `scoring_indices` is shorter than `played`.
- **Shortcut:** `shortcut = True`. Straights allow rank steps of 1 or 2. Four Fingers and Shortcut together give 4-card straights with gaps.
- **Straights:** Ace can be low or high, with no wrap-around. Ranks are unique, so duplicate ranks never extend a run.
- **Hand choice:** `evaluate` returns the highest-ranked hand type the cards contain, using a fixed hierarchy rather than the score. Verify this against the game.

Test table to write first: (cards, rules) → (hand type, scoring indices), covering Four Fingers, Shortcut, both, Ace-low, Ace-high, and K-A-2 (not a straight).

## 6. RNG streams

**Decided:** separate, purpose-keyed streams derived from one root seed. Not a single shared generator.

| Option | Pros | Cons |
|---|---|---|
| One shared generator | Simple | Any change in call order (a shop reroll) shifts the deck. Breaks experiments. |
| Mutable `random.Random` per purpose | Familiar | Not pure; copying state is awkward |
| **Counter-based streams keyed by (purpose, context)** | Pure, cheap to copy, independent | Slightly more code |

Design:

- **Root seed:** one integer per run. Passed by the user, the test, or the experiment.
- **Keys:** `stream_key("shuffle", ante=2, round=1)` → `"shuffle/ante=2/round=1"`. Context is part of the key, so a round's deck order does not depend on how many times the shop was rerolled.
- **Purposes:** `shuffle`, `shop`, `pack`, `boss`, `tags`, `effect` (random card effects such as Lucky), and so on.
- **Draw:** `value = splitmix64(stream_key_hash(root, key), counter)`. Only the counter changes. It is stored in `RngState.counters`, so `step()` stays pure.
- **Portability:** splitmix64 on Python ints. Not `hash()` (salted per process) and not `random.Random` seeded from strings.
- **Agent randomness is separate.** Policy sampling uses its own RNG and is never mixed into the game's streams.

Invariant test: changing shop or reroll logic must leave deck order in later rounds unchanged for the same root seed.

## 7. CLI and testability

**Plan:** a `balatro` command with two front ends over the same core.

- **Interactive play:** `petercliengine.cliengine.CLIEngine`. It already provides typed command patterns (`"play <cards:int> ..."`), a REPL with history and readline, and handlers that return dicts with a `"type"` key. The `Session` object is its context: current state, content store, action history, seed.
- **Batch and tests:** plain `argparse` subcommands. `replay <script>` runs a file of commands and compares output (golden tests). `balatro-ml sim` (in `balatro.rl`, not the game CLI) runs many seeds with a policy and prints stats. `validate-content` runs the loader checks. `CLIEngine.run_command(ctx, text)` lets pytest drive the REPL without a terminal.

Rules of the split:
- The CLI holds no game logic. It calls the engine and formats results. A `--json` output keeps it machine-readable.
- `petercliengine`'s `cliengine.py` is vendored, unmodified, at `src/balatro/vendor/petercliengine/` (see its README). The core engine does not import it, so the CLI can be removed without touching the rules. Changes go to the upstream repo and are then re-copied.

## 8. Build order

1. `enums`, `cards`, `hands`, with hand-computed tests.
2. `content` loader against `hands.yaml` and `planets.yaml` only.
3. `scoring` for one blind with no jokers.
4. `engine` for one blind (play and discard until win or loss).
5. Shop, consumables and antes.
6. Jokers, one family at a time.
7. RL environment and baselines. Deferred: see section 0 (tenet 1).

## 8b. Early open questions (historical)

Settled or moved since; kept for the record. Current rulings are in section 13.

1. Pure immutable state, or mutable state with explicit copies? Measure once the engine runs.
2. Hand hierarchy: confirm that the chosen hand is the highest-ranked type, not the highest score.
3. Copy jokers: confirm Blueprint and Brainstorm targets, and whether they copy the copied joker's effect in full.
4. Pack and reorder rules: which phases allow reordering, and whether packs can be opened outside the shop (blind rewards).
5. Scope of the first milestone: which blinds and whether to include the shop.
6. Are content values verified against the wiki, or are the numbers placeholders until tests confirm them?

## 9. Jokers: content, triggers, and open questions

### Content

`src/balatro/data/jokers.yaml` holds all 150 base-game jokers, transcribed from the list provided. Each has name, cost (null for legendary), rarity, unlock, effect type (mult, chips, xmult, money, retrigger, misc), trigger (independent, on_scored, on_held, on_discard, on_played, on_blind_select, on_other_jokers, mixed, none), the effect text as given, and `impl` plus `status`. All 150 are implemented. The loader checks rarity, cost-versus-legendary, effect type, trigger, and that any implemented joker has a registered class.

### Why the current pipeline is not enough

The scoring pipeline (section 4) calls only `on_hand_played`, once per hand. Jokers in the list need more than that:

| Need | Examples | What is missing |
|---|---|---|
| Per-card effects | Greedy, Scary Face, Fibonacci | Per-card dispatch exists in the hook signature but is not yet called per card |
| Retriggers | Hack, Dusk, Seltzer, Sock and Buskin, Hanging Chad, Mime | Card effects must repeat before the tally is final |
| Held-in-hand | Raised Fist, Baron, Shoot the Moon, Reserved Parking | Done: the held stage (scoring.py step 4) runs once for every hand played, so Reserved Parking rolls for each held face card on each hand, never at round end |
| Discard and round-end | Faceless, Trading Card, Mail-In Rebate, Egg, Gift Card | No discard or round-end hooks wired |
| Copy | Blueprint (right), Brainstorm (leftmost) | Needs resolution of a joker's effect through another slot, with cycle guard |
| Scaling state | Ride the Bus, Green Joker, Hologram, Vampire, Obelisk, Lucky Cat | Joker objects in RunState have no per-run state |
| Rule modifiers | Four Fingers, Shortcut, Splash, Pareidolia, Smeared Joker | Partly done for detection; Splash and Pareidolia not done |
| Deck and consumable changes | DNA, Midas Mask, Marble Joker, Certificate, Hiker, 8 Ball, Riff-Raff | Needs a deck-mutation API and a consumable pool |
| Probability | 1 in N effects, Oops! All 6s | Needs a probability helper on the "effect" stream |

### Proposed structure

1. **Stages** for one played hand, in order: scoring cards (with retriggers), held-in-hand cards, then passive and rule effects, then jokers in slot order. Per-card joker effects run in the joker stage over the scoring cards.
2. **Categories with parameters** for the regular jokers. A small set of classes covers most of the list: flat bonus, hand-type bonus (contains a Pair, and so on), per-card bonus (by suit, rank, or face), held-in-hand bonus, retrigger, discard, and blind-select. Each joker is that class plus YAML parameters, so `greedy_joker` becomes "per-card +3 mult where suit is Diamonds".
3. **Bespoke classes** for copiers, scaling and state, deck and consumable changes, destruction, and rule modifiers.
4. **Per-run joker state** lives on a `JokerInstance` (joker id, counter, and sell value) in `RunState`, so jokers stay immutable.

### Open questions at the time (historical; answered in section 13)

Ordering and triggers:
1. Per-card jokers (Greedy, Fibonacci, Scary Face, and so on): run after all cards (current rule), or interleaved with each card as the game does?
2. When a card is retriggered (Hack, Seltzer), do per-card joker effects also repeat? Do they repeat for Mime's held cards?
3. Dusk, Acrobat, Seltzer: how is "final hand" or "next 10 hands" counted, and does Hanging Chad's extra retrigger apply to the first card only if it is a scoring card?

Copy:
4. Can Blueprint or Brainstorm copy passive rule jokers (Four Fingers, Shortcut, Splash, Pareidolia, Smeared Joker)? My default: no, they are not copyable.
5. Brainstorm copies the leftmost joker. If the leftmost joker is itself a copier, do we follow the chain (current plan), or is it inert?
6. Can a copier copy a joker that destroys or creates other jokers (Madness, Riff-Raff)?

State and destruction:
7. Joker Stencil: does it count itself as an empty slot? I assume yes, since the text says "included".
8. Ride the Bus and Obelisk: "scoring face card" and "most played hand" under Pareidolia, which makes every card a face card. Does Pareidolia count?
9. Green Joker and Ramen: can they go below zero or below X1? My default: no. Ramen floors at 0 and Green Joker at 0.
10. Madness: destroys a random joker. Can it pick itself? Does it count Madness itself in "random Joker"?
11. Ceremonial Dagger: when the joker to its right is Blueprint or Brainstorm, what is destroyed and what sell value is doubled?
12. Campfire resets when a boss is defeated. Does Chicot's effect (disabling boss effects) stop that reset?
13. Riff-Raff and Cartomancer when there is no room: does the creation fail silently? "Must have room" implies it does.

Deck and probabilities:
14. Oops! All 6s doubles listed probabilities. Does that apply to the "1 in N" effects of Gros Michel, Cavendish, Bloodstone, Space Joker, and 8 Ball, and to the Business Card?
15. Hiker and Midas Mask change cards permanently. Should card state include a permanent bonus-chips field and an enhancement override?
16. Certificate, DNA, and Marble Joker add cards. Which RNG stream do they draw from, and how do they interact with the Hanging Chad ordering?

Round-based random:
17. The Idol, Ancient Joker, Mail-In Rebate, To Do List, Castle: they pick a suit or rank that changes each round. Is that drawn from the "effect" stream keyed by ante and round?
18. Yorick: "every 23 cards discarded" is cumulative across the run, not reset each round. Confirm.

Rules and text:
19. Splash, Pareidolia, and Smeared Joker: with Four Fingers, do they interact by shifting which cards score?
20. The list's text is used as the description. Should some parameters, like "6 hands" or "23 cards", move into YAML fields so the text cannot drift from the number?

Economy and legendary:
21. Credit Card: the -$20 debt floor applies at all times, not only as the joker's own rule. Confirm it lives in the economy layer.
22. Legendary jokers are unlocked by the Soul card. Do they appear in packs only, not the shop?

### Not done in this step

- Pipeline and category classes are not implemented. The next step waits on the open questions above, especially 1, 4, and 5.
- The unlock column is kept as text. It doesn't affect a simulation run unless we model the unlock system.

## 10. Decisions from clarifications

Resolved questions from section 9 are recorded here. Section 9 is kept as the history.

### Scoring order

- Per-card jokers run **interleaved, card by card**. For each scoring card in played order: the card's own effects (with retriggers), then each joker's per-card effect for that card, in slot order. Then held-in-hand effects. Then per-hand joker effects, in slot order.

### Copying (Blueprint and Brainstorm)

- The uncopyable list (29 jokers, identical for both copiers) is in `jokers.yaml` as `copyable: false`.
- **Blueprint** copies the joker to its right. If that joker is uncopyable, empty, or absent, Blueprint does nothing.
- **Brainstorm** copies the leftmost joker. If Brainstorm is leftmost, it does nothing. Brainstorm copies whichever joker is leftmost right now. Reordering jokers is allowed at any time outside a hand's scoring, so a move changes the copy at once; the order cannot change while one hand is being scored, so the copy is fixed for that hand. (Decided 2026-12-05; this replaces the earlier round-end rule.) If the leftmost joker is Blueprint, Brainstorm copies whatever Blueprint is copying.
- Neither copies: debuffed jokers, the source's edition effects, the source's stickers, or the source's accumulated state. A copy reads the source's **current final value**. It does not grow on its own.
- Copies resolve through the same resolver: follow copier links through the slot order with a cycle guard, then run the resolved joker's effect with the copier's slot kept for ordering.

### Pareidolia

- One global flag that makes every card a face card for every face check: joker effects, boss blinds, and card rules alike. Ranks, suits, and chip values stay as they are.

### Joker Stencil

- Counts empty joker slots, and counts itself as one of them. Confirm (section 11).

### RNG

- A joker that has already been obtained does not reappear unless Showman is owned. Resolved: "already obtained" means currently owned (see section 13).

### Confirmed clarifications

- Blueprint and Brainstorm that copy each other do nothing.
- Joker Stencil counts itself: with only Stencil owned in 5 slots, it is X5.
- Showman removes the restriction on Jokers, Planets, Tarots and Spectrals already in possession. Its text says "in the possession", which may mean currently owned rather than ever obtained. Resolved: it refers to currently owned items for the current game (see section 13).
- A copier's own edition applies to the copy.

## 11. Open questions

Answered ones are in sections 13 and 17. Still-open ones are in [mechanism_questions.md](mechanism_questions.md).

## 12. Scoring order and modifiers (current)

Supersedes the stage order in section 4 and section 9.

Order follows the wiki's activation sequence (Guide: Activation Sequence), checked 2026-12-03. Changed from the earlier order: independent jokers now run after held-in-hand cards, and an on-played stage was added.

1. **Boss blind effects** (for example The Flint's halving).
2. **On-played jokers,** in slot order, before any scoring (Green Joker's scaling, DNA, To Do List).
3. **Scoring cards, left to right.** For each card, repeated once per retrigger (Red Seal and joker retriggers add): its base chips, its scored enhancement (only triggers marked `scored`), its seal (Gold seal money), its edition, then each joker's per-card hook for that card, in slot order. Debuffed cards are skipped.
4. **Held-in-hand cards,** left to right. For each card, repeated per retrigger (Mime): its held enhancement (Steel), then each joker's held hook (Raised Fist, Shoot the Moon, Baron), in slot order.
5. **Joker editions and independent jokers,** left to right: a joker's Foil or Holographic bonus, then independent jokers (Fortune Teller, The Duo, Blackboard), then jokers that depend on other jokers (Baseball Card), then a joker's Polychrome bonus.
6. **Consumable effects:** Observatory multiplies planet effects by 1.5 for their specified hands.
7. **Plasma balance:** on the Plasma Deck, chips and mult are balanced.
8. `total = floor(chips × mult)`.

Stage 4 comes before stage 5, so Steel's X1.5 applies before a Joker's +Mult. The order matters for the score: `(base + 4) × 1.5` and `base × 1.5 + 4` differ.

### Enhancements, seals, editions, stickers

- Data: `enhancements.yaml`, `seals.yaml`, `editions.yaml`, `stickers.yaml`. Every enhancement has a `trigger`. Scoring applies an enhancement only at its trigger, so Steel does nothing when played.
- A card has at most one enhancement, at most one seal, and at most one edition. A joker always has an edition, with `base` as the default. A playing card also takes an edition, with `base` as the default: Foil, Holographic or Polychrome only. Playing cards cannot be Negative (section 13). Aura, which adds an edition to a playing card, is deferred with the consumables.
- Editions carry shop and sell costs (`cost_joker`, `cost_consumable`, `cost_card`) and `slot_bonus` (Negative). Negative consumables can exceed the consumable limit (Perkeo).
- Stickers: Eternal and Perishable conflict. Rental is compatible with both. The `excluded` lists are the jokers that cannot take a sticker naturally. Legendary jokers are excluded from Perishable.

### Half Joker and Stone cards

- Stone cards count toward the played-card count, so a pair plus two Stone cards is 4 cards and does not trigger Half Joker.
- A Stone card keeps its hidden rank and suit on the `Card` (no `rank: None`). `hands.evaluate` leaves Stone cards out of hand detection and always scores them. A Stone card has no rank chips; its +50 is the enhancement. Stone cards are covered in section 13.

### Not yet implemented

Done in M3 (roadmap.md): joker editions and stickers on instances, and per-run joker state (`JokerInstance`).

- Glass destruction, Lucky rolls, and the Blue and Purple seal effects (round and discard stages). Gold enhancement's $3 at round end is paid by `economy.gold_cards`.
- Pareidolia, Eternal protection from destruction, and Showman (see section 13).

### Implemented from the confirmed answers (section 13)

- Stone cards: excluded from hand detection, always score, no rank chips.
- Flush and Straight Flush: decided from the non-Wild cards actually played, with no search over suits. A suit qualifies when its cards plus the Wild cards reach the flush length (4 under Four Fingers, 5 otherwise). Wild cards with no non-Wild cards form a flush alone.
- Scoring cards are only the cards that form the hand. A straight scores every played card whose rank is in its run, so in 2-2-3-4-5 with Four Fingers both 2s score. A flush scores its suit cards and Wild cards. A Straight Flush with different fours scores all five cards when they cover both.
- Straight Flush: any flush plus any straight in the same played cards. The two may use different cards (for example Four Fingers), and the scoring cards are the union of both. Recheck the union rule on the Straight Flush wiki page (`scripts/wiki.sh Straight_Flush`).
- Wild cards count as every suit for suit checks via `Card.counts_as_suit`.
- Retriggers: each scoring card repeats its whole per-card block once per retrigger. Sources add: the Red Seal (`seals.yaml`) plus `JokerBase.retriggers(ctx, card, played, scoring_cards)`.
- Gold seal: $3 per scoring play, repeated by retriggers. It is returned as `ScoreBreakdown.money` and added to run money at once.
- Debuffed cards: skipped entirely, including their per-card joker hooks.

## 13. Mechanism answers (confirmed)

Settled rulings: the owner's decisions and rules the wiki settled. Where an answer differs from an earlier default, the answer here wins. Rulings where the wiki is silent are in section 17. Open items and wiki divergences are in [mechanism_questions.md](mechanism_questions.md).

### Scoring and retriggers

- Jokers generally do not trigger for debuffed cards. Exceptions are to be listed as they come up.
- Retriggers (Red Seal, Hack, Dusk, Seltzer, Sock and Buskin, Hanging Chad, Mime) repeat the card's enhancement and per-card joker effects, not only its base effect.
- Hanging Chad and a Red Seal on the same card both add. Hanging Chad does not retrigger the Red Seal's extra trigger. Example: a Red Seal card played as the first scoring card with Hanging Chad scores 4 times in total: the initial trigger, two from Hanging Chad, and one from the Red Seal.
- Money from scoring (Gold seal, Business Card, Golden Ticket, Rough Gem) goes to run money immediately.
- Joker editions apply after the joker's own effect.

### Editions on playing cards

- Playing cards take editions. `base` is the default. A playing card has at most one edition.
- Allowed on playing cards: Foil, Holographic, Polychrome. Not allowed: Negative.
- A playing card's edition applies at its scoring step (section 12): Foil adds chips, Holographic adds mult, Polychrome multiplies mult.
- Aura (adds an edition to a playing card) is deferred with the consumables.

### Stone cards

- Stone cards belong to no suit or rank for hand-forming purposes and cannot form poker hands. They are always part of the scoring hand, and they score their chips.
- A Stone card keeps its original (hidden) suit and rank under the enhancement. If the enhancement is changed, for example to Gold via The Devil, the original suit and rank come back. Strength, The Moon, The World, The Star, The Sun, and Sigil can change a Stone card's enhancement without revealing it. Those consumables are to be detailed later.
- Pareidolia makes Stone cards count as face cards, so face-card effects apply to them. Midas Mask converts a Stone card to Gold and returns it to its original hidden suit and rank.

### Money and rental

- Rental's $3 is charged at end of round, before round payouts (including Gold card payouts).
- Gold enhancement: a Gold card pays $3 at end of round for each Gold card still held in hand. Cards played do not pay it.

### Jokers and copies

- A copier's own edition applies to the copy. The copied joker's edition does not transfer. This matches section 10.
- Eternal jokers are protected from both Ceremonial Dagger and Madness. Madness still gains its X0.5 when its random pick is an Eternal joker, since it is not destroyed. Ceremonial Dagger gains only when it actually destroys a joker, so it gains nothing from an Eternal target.
- Perishable debuff: a debuffed joker still counts toward the joker count and Abstract Joker, but its effect is off.
- Invisible Joker copies keep almost all properties of the original: scaling, edition, and stickers. Exceptions: a Negative edition is removed from the copy, and copying a second Invisible Joker resets its counter to 0/2. Showman: see below.
- Perkeo copies consumables. The copy has no modifiers other than the Negative edition it creates. Booster pack modifiers and their chances are deferred to the RNG and chances work (see [mechanism_questions.md](mechanism_questions.md)).
- Showman's "already in the possession" means currently owned items in the current game, not ever-obtained items.
- Scaling jokers (Ride the Bus, Green Joker, Hologram, and so on) keep a per-run counter on each joker instance, as in section 9 (`JokerInstance`).

### Editions and slots

- Negative jokers do not take a joker slot. The joker's effect is that it adds capacity, not an extra slot. Selling a Negative joker is almost never worth it, since it frees no slot for a better joker. Exception: a player who is broke and needs the money more than the joker.

### Enhancements and seals

- Wild cards count as every suit for any joker that gives a suit-based bonus. Examples: Ancient Joker, Castle, Seeing Double, Flower Pot, Blackboard, the Sinful Jokers (such as Lusty Joker), and the suit-oriented Jokers (such as Rough Gem).
- Glass cards break after all scoring of a hand. Retriggers do not roll the break chance again.
- Blue seal: applies to the final hand actually played in the round, if the seal card is held in hand at that point.
- Purple seal: creates a Tarot for each sealed card that is discarded, while a consumable slot is free. Several sealed cards in one discard each give a Tarot (owner's ruling, 2026-12-05). The Hook's forced discards count. When the slots fill, the remaining sealed cards give nothing. Code: `consumables.purple_seal_tarots`.
- Gold seal: $3 each time the sealed card is played and scores. Retriggers from joker effects each add another $3.
- Oops! All 6s affects every listed probability in the game, including ones with undesirable results such as Cavendish's extinction chance. The one exception is the 1 in 4 flip chance in the X-ray Vision challenge. Challenge modes are deferred.

### Planet unlocks

- Eris (`flush_five`), Ceres (`flush_house`) and Planet X (`five_of_a_kind`) only appear in shops and celestial packs after their hand has been played in the current run (`requires_played` in `planets.yaml`, enforced by `consumables.planet_unlocked`).
- "Played" means a hand that was actually played. Discards do not count, and nor do cards later destroyed by The Hanged Man.
- Only the evaluated top hand type counts. Playing a Flush Five does not unlock Flush House or Five of a Kind. Its own planet is unlocked.
- The unlock lasts for the whole run, across blinds and antes. It resets with a new run.
- No delay: the planet is eligible in the shop or pack straight after the hand that unlocked it.
- The High Priestess also respects the gate. It creates only planets that are unlocked.
- The Fool recreates the last Tarot or Planet used. Any planet it recreates has already passed the gate, so no extra check.
- Black Hole upgrades every hand's level, including these three hands. It does not unlock the planets.
- Gated planets never appear in Arcana or Buffoon packs. Pack gating is handled later with the pack work.
- Played-hand tracking is `RunState.played_hands`, so the unlock is part of the saved state and replays of the same seed stay identical.

### Deferred

- Black Hole and The Soul spawn chances in the spectral pool (reduced in the Arcana and Celestial packs) are set with the RNG work. The data is in `spectrals.yaml`.
- Challenge decks (including Typecast) are a separate topic, to be recorded and detailed later.
- Chances inside pack pools (which tarot, spectral or joker a pack shows), consumable chances (including The Soul and Black Hole), and stake sticker unlocks are deferred. Shop rarity weights, booster kinds and sizes, and voucher odds are in `shop.yaml` and `packs.yaml`. See [mechanism_questions.md](mechanism_questions.md).

### Wiki answers (2026-12-03)

Answers from balatrowiki.org, checked against the wiki's wikitext. They resolve section 9 questions by number, and mechanism question 30. Where an answer conflicts with an earlier default, this wins. Full sources and edge cases are in [wiki_review.md](wiki_review.md).

- **Section 9, Q1, Q2 (per-card timing, retriggers):** per-card jokers are interleaved, and they repeat with each retrigger, including Mime's held-card repeats. See section 12.
- **Q3 (Dusk, Acrobat, Seltzer, Hanging Chad):** Dusk retriggers every played card in the final hand of the round. Acrobat gives X3 on the final hand of the round. Seltzer lasts 10 hands and is removed after the 10th is retriggered. Hanging Chad retriggers the first scoring card twice. Counts are per hand played, not per round.
- **Q4 (passive rules copyable?):** no. Blueprint cannot copy passive modifiers, and the 29 uncopyable jokers match the wiki's per-joker data exactly.
- **Q5 (Brainstorm chain):** a leftmost Blueprint is followed, so Brainstorm copies what Blueprint copies. Brainstorm leftmost does nothing.
- **Q6 (copier and destroyer jokers):** not settled by the wiki. Madness is copyable, but whether a copied Madness destroys a joker is not stated.
- **Q8 (Ride the Bus, Obelisk with Pareidolia):** Pareidolia counts. It applies to other jokers' effects, so Ride the Bus resets every hand under it.
- **Q9 (Green Joker, Ramen floors):** Green Joker floors at +0. **Ramen** floors at X1, not 0. It loses X0.01 per discarded card, including Hook discards, and self-destructs after 100 discards in total. The previous default of 0 is wrong.
- **Q10 (Madness):** cannot destroy itself. Prefers non-Eternal jokers. With only Eternal jokers it still gains X0.5 but destroys nothing. Does not destroy on a Boss Blind.
- **Q11 (Ceremonial Dagger):** destroys the joker to its right when a blind is selected and gains Mult equal to twice that joker's sell value. Nothing happens if the Dagger is rightmost or the target is Eternal. Destroying a copier such as Blueprint is allowed.
- **Q12 (Campfire and Chicot):** unanswered. Campfire resets when a Boss Blind is defeated. The wiki does not say whether Chicot changes this. The reset is kept as the default.
- **Q13 (Riff-Raff with no room):** creates nothing. Exceptions: when all slots are full at blind selection and Ceremonial Dagger destroys a joker to Riff-Raff's left, one more joker is created; when Dagger or Madness destroys a Negative joker in that state, a non-Negative joker is created. Riff-Raff can create Cavendish once Gros Michel has been destroyed in the run.
- **Q14 (Oops! All 6s):** applies to every listed probability, including Cavendish's extinction chance and Gros Michel's.
- **Q15 (Hiker, Midas Mask):** Hiker's +5 chips per scored card is permanent, stacks, survives sale and enhancement change, so the card needs a permanent bonus-chips field. Midas Mask turns scoring face cards into Gold and overwrites other enhancements. Permanence of the Gold conversion is not stated on the page, so it is unconfirmed.
- **Q16 (Certificate):** adds a random card to hand at round start, with random rank, suit and seal. The card stays in the deck. RNG stream still open.
- **Q17 (round-based random):** The Idol picks a random non-Stone card from the deck at the end of each round and uses its rank and suit. Castle picks a suit proportional to the deck's suit composition each round. Ancient Joker picks evenly among the three suits it is not using. Mail-In Rebate picks a rank each round, weighted by the deck. The RNG stream is not named by the wiki, so the stream is still a design choice.
- **Q18 (Yorick):** cumulative. +1 per 23 cards discarded, with no per-round reset on the page.
- **Q19 (Splash):** every played card counts for scoring, and its extra cards also trigger seals, enhancements and joker effects.
- **Q21 (Credit Card):** the -$20 floor is a Credit Card effect. Without an owned Credit Card, the floor is $0. Selling a Credit Card while in debt blocks buying until the debt is cleared. Green Stake earns no interest.
- **Q22 (Legendary jokers):** only from The Soul, which replaces a card in an Arcana or Spectral slot with a 3 in 1000 chance. They are never sold in the shop. Their code buy price is 20, but the data keeps null because they are not shop items.
- **Mechanism Q30 (discard hooks):** Faceless Joker, Trading Card and Burnt Joker fire once per discard action (Burnt on the first discard action of each round; Trading Card on the first discard of a blind, single card only; The Hook's forced discard of a single card also triggers it every time, since it does not use a discard: wiki, Trading_Card). Mail-In Rebate fires once per matching card.
- **Mechanism Q20 (Purple Seal):** decided, see the Purple seal line under Enhancements and seals.
- **Ox (section 15, Q3):** ties are broken at random. The most played hand is fixed at the start of each ante. Royal Flush counts as Straight Flush. Only the scoring hand's type counts.
- **Hand hierarchy (section 6, Q2):** the highest-ranked hand type wins, regardless of level or score.
- **Plasma averaging (open):** the Plasma balance averages chips and mult as exact numbers, with no rounding. The wiki page checked does not state rounding, so this is a design choice until confirmed in game.
- **Stake sticker and deck data:** unlocks are "win any deck on this stake or harder", not "win on this stake".
- **Starting values (rules.yaml):** 4 hands (Hands page), 3 discards (Discards page; 2 on Blue and above), 8 hand size (Hand size page), $4 starting money (Money page), 5 joker slots (Joker slot page), 2 consumable slots (Consumable slot page). The earlier note that these were unverified is resolved.
- **Round payouts for unused hands:** $1 per unused hand on the Cash Out screen, $2 in Green, none under The Omelette or Mad World (Hands page). Not yet modelled in the engine.

Wiki re-checks and the places where the engine still differs from the wiki are listed in [mechanism_questions.md](mechanism_questions.md), section 1.

## 14. Main loop structure

Status: the loop is in place and tested, with round-end money and multiple antes. The shop, packs and vouchers are implemented (see [shop.md](shop.md)). Blind select (skip, boss draw, boss reroll) is implemented. Tarot and spectral effects (not the joker ones) and the boss rules are implemented; all skip tags are applied (the joker tags wait for jokers, see tags.md).

### Phases and transitions

```
BLIND_SELECT --SelectBlind--> PLAYING --round won--> SHOP --LeaveShop--> BLIND_SELECT
                                  |                    (a boss win raises ante, next blind = small)
                                  +--hands or cards out--> LOST
boss win in the final ante (rules.max_ante) --> WON
```

- `new_run` starts in `BLIND_SELECT` for the first small blind, like every later blind. `SelectBlind` deals it. Tests that need a round start with `tests/helpers.started_run`.
- `RunState.next_blind` is the blind the next `SelectBlind` starts. A round won moves it to big, then boss, then small in the next ante.
- `RunState.round` is kept after a win or a loss (for inspection) and cleared on entry to `SHOP`.

### One step

`step(state, store, action)`:

1. Check the action is in `legal_actions(state, store)`. Otherwise raise `ValueError`.
2. Run the action's handler (one per action type, in `engine._HANDLERS`).
3. `_settle` checks round end. A round won calls `_finish_round`, which runs `_ROUND_END_STAGES` in order, then enters `SHOP` (or `WON`). Hands or cards out sets `LOST`.

### Legal actions by phase

| Phase | Actions |
|---|---|
| any non-terminal | `MoveJoker`, `MoveConsumable` (reordering) |
| `BLIND_SELECT` | `SelectBlind(skip=False)`; `SelectBlind(skip=True)` for small and big blinds; `RerollBoss` when a voucher allows it |
| `PLAYING` | `PlayCards`, `Discard`, `UseConsumable` (targets are hand positions where the item needs them) |
| `SHOP` | `LeaveShop`, `BuyOffer` (affordable, with room, implemented), `OpenPack` (pack, affordable), `Reroll` (affordable), `SellJoker`, `SellConsumable`, `UseConsumable` for consumables that need no hand targets (the shop has no hand). |
| pack overlay (`RunState.pack` set, phase still `SHOP`) | `PickPackItem` (applicable choices with no targets, with room for jokers), `SkipPack`. Nothing else. |
| `WON`, `LOST` | none |

A feature is switched on by enumerating its actions in `legal_actions`. An action that is not enumerated is rejected as illegal by `step`. `legal_actions(state, store)` takes the content store; the store is optional and defaults to the bundled content.

### Where each feature plugs in

- **Shop** (`shop.py`): `generate_shop` returns the state with `shop` set, on every entry to `SHOP`. Offers are fixed slots (random cards first, then packs, then the voucher); a bought slot becomes `None`, and `reroll` replaces only the random slots. Prices are computed from the list price and the current discount vouchers (`offer_price`). Every draw uses `RunState.rng`, so the shop continues the run's streams.
- **Packs** (`packs.py`): `open_pack`, `pick_pack_item`, `skip_pack`. An open pack lives in `RunState.pack`, and the overlay rule above hides the rest of the shop.
- **Vouchers** (`vouchers.py`): a permanent rule change (hands, discards, hand size, joker slots, consumable slots) is applied to `RunState.rules` at purchase. Ongoing effects are read from `RunState.vouchers` with `voucher_active`. Data is `data/vouchers.yaml`.
- **Round-end economy**: stages in `_ROUND_END_STAGES`, in the order listed in section 13. Implemented: sticker round end (Rental, Perishable), blind reward, Investment, unused hands, Gold card payout, interest. End-of-round joker hooks are still to come.
- **Consumables**: `consumables.use_from_slot` takes the item out of its slot and `consumables.use_item` runs it (planets, tarots, spectrals). Hand targets come from the item's `targets` and `up_to` fields. Effects that need jokers are not implemented and are never legal. See section 16.

### Known gaps in content

- `blinds.yaml` has only small and big. Boss selection needs boss content (with its `effect` key). The loop test registers a placeholder boss on its own store copy.
- `rules.yaml` and `hands.yaml` are the only inputs to `new_run`, apart from deck and voucher data. Shop odds and prices come from `shop.yaml`, `packs.yaml`, `jokers.yaml` and `vouchers.yaml`.
- Tag gaps: all 24 tags are applied (see [tags.md](tags.md)). Joker tags wait while no eligible joker is implemented. Tag unlock conditions are not checked.
- Shop and pack gaps (updated after M5 and M7): editions in shop offers are rolled from the wiki odds in `modifiers.py`; Standard packs offer playing cards; Illusion and Magic Trick are implemented (Illusion seals are open, Q33); Liquidation's sell cut is implemented; Petroglyph is bought as a refused item because unlocks are not tracked. Vouchers with ongoing effects (Seed Money, Money Tree, Telescope, Observatory, Omen Globe, Hone, Glow Up, Hieroglyph) are applied (see `vouchers.py`).

## 15. Blinds, antes, and stakes: data and hardcoded behavior

The three tables from the source list are now data. Their numbers and text live in YAML, and the behavior they describe does not.

**In data (`src/balatro/data/`):**
- `blinds.yaml`: all 30 blinds (2 blinds, 23 bosses, 5 showdown bosses). `chips_multiplier` is the score target as a multiple of the ante's base chips. `min_ante` is `null` for "Any". `matador_compatible`, `reward`, and `description` are recorded as given.
- `antes.yaml`: base chips for antes 0 to 39 in three columns (White, Green, Purple). `showdown` is true at antes 8, 16, 24, and 32. Ante 39 is stored as `.inf` because the game's value overflows.
- `stakes.yaml`: names, game order (`level`), description, and the deck each stake unlocks.

**Hardcoded, implemented in code (the loader only warns until then):**

Boss effects, one effect key per boss in `blinds.yaml`:

| Blind | Effect key | Rule to implement |
|---|---|---|
| The Hook | `boss.the_hook` | Discard 2 random cards after each hand played. |
| The Ox | `boss.the_ox` | Playing the most-played hand sets money to $0. |
| The House | `boss.the_house` | First hand is drawn face down. |
| The Wall | `boss.the_wall` | No special rule beyond the 4x target. |
| The Wheel | `boss.the_wheel` | Each card drawn has a 1 in 7 chance of being face down. |
| The Arm | `boss.the_arm` | Playing a hand decreases its level. |
| The Club | `boss.the_club` | Club cards are debuffed. |
| The Fish | `boss.the_fish` | Cards drawn face down after each hand played. |
| The Psychic | `boss.the_psychic` | Must play exactly 5 cards. |
| The Goad | `boss.the_goad` | Spade cards are debuffed. |
| The Water | `boss.the_water` | Start the blind with 0 discards. |
| The Window | `boss.the_window` | Diamond cards are debuffed. |
| The Manacle | `boss.the_manacle` | Hand size -1. |
| The Eye | `boss.the_eye` | No hand type may repeat within the blind. |
| The Mouth | `boss.the_mouth` | Only one hand type may be played this blind. |
| The Plant | `boss.the_plant` | Face cards are debuffed. |
| The Serpent | `boss.the_serpent` | After each play or discard, always draw 3 cards. |
| The Pillar | `boss.the_pillar` | Cards played earlier this ante are debuffed. |
| The Needle | `boss.the_needle` | Only one hand may be played. |
| The Head | `boss.the_head` | Heart cards are debuffed. |
| The Tooth | `boss.the_tooth` | Lose $1 per card played. |
| The Flint | `boss.the_flint` | Base chips and mult are halved. |
| The Mark | `boss.the_mark` | Face cards are drawn face down. |
| Amber Acorn | `showdown.amber_acorn` | Flips and shuffles all Joker cards. |
| Verdant Leaf | `showdown.verdant_leaf` | All cards debuffed until one Joker is sold. |
| Violet Vessel | `showdown.violet_vessel` | No special rule beyond the 6x target. |
| Crimson Heart | `showdown.crimson_heart` | One random Joker is disabled each hand. |
| Cerulean Bell | `showdown.cerulean_bell` | One card is always selected. |

Boss selection (`blinds.py`): `assign_boss` draws the boss when an ante starts, from the pool filtered by `min_ante` and `showdown`. Only bosses with the fewest appearances (`RunState.boss_counts`) are eligible, so no boss repeats until all have appeared. Showdown Blinds come only at multiples of `rules.max_ante` (8, 16, ...). Boss rules are applied from `bosses.py`: at deal (debuffs, face-down), at play and discard (void plays, Hook, Serpent), and at blind start (Needle, Water, Amber Acorn, Crimson Heart), with money and level effects after each play (Tooth, Ox, Arm). Verdant Leaf and Cerulean Bell are implemented (2026-12-06). See section 16.

Stake effects, one key per stake in `stakes.yaml`:

- **Red:** a Small Blind pays no reward money.
- **Green and Purple:** the required score scales faster per ante. The per-stake numbers are in `antes.yaml`, so the engine reads the column for the current stake. No extra formula is needed.
- **Black:** the shop can offer Eternal Jokers, which cannot be sold or destroyed.
- **Blue:** -1 discard per round.
- **Orange:** the shop can offer Perishable Jokers, which are debuffed after 5 rounds.
- **Gold:** the shop can offer Rental Jokers, which cost $3 per round.

Decks are in `decks.yaml` and `decks.py`. `new_run(seed, store, deck=...)` applies a deck's changes to the rules, builds the run's cards once (so every round uses the same deck), and adds its starting consumables and vouchers. Implemented: the rule changes (hands, discards, hand size, slots, money, blind size), Abandoned (no face cards), Checkered (26 spades and 26 hearts), Erratic (random ranks and suits from the `deck_build` stream), Plasma (chips and mult averaged at scoring, stage 7 in section 12), and Green (round-end money for unused hands and discards). Ghost's spectrals in the shop and Anaglyph's Double Tag after each boss are implemented (M7). Ghost's starting Hex is not, so that card cannot be used yet. The starting vouchers are stored on the run but do nothing until vouchers are loaded. Deck unlock conditions are recorded as data only. Nothing checks or records them. Without a deck, a run uses the base rules, so the Red Deck's +1 discard is not in the default run. Stakes accumulate (wiki, Stakes page: each stake applies all previous stakes' modifiers). Red, Blue, Green and Purple effects, and the sticker rules, are implemented. Green Stake does not remove interest; the Green Deck does.

**Open questions for this section:**
1. Resolved (wiki, 2026-12-03): a Purple (or higher) run reads the Purple column only. The Green column is not added on top.
2. `rules.yaml`'s `ante_base_chips` now matches the White column of `antes.yaml`. The loader checks this, so the two cannot drift apart again. Making `rules.yaml` read from `antes.yaml` directly is still open.
3. Resolved (wiki, 2026-12-03): the Ox breaks a tie at random, and the most played hand is fixed at the start of each ante. See section 13.
4. Open: endless antes 9 to 13 match the wiki's formula only when the result is truncated to two significant figures. The wiki says "rounded". The data keeps the truncated values for now. Confirm against the in-game Collection values before changing anything.

## 16. Consumable and boss rules (implemented 2026-12-05)

Sources: balatrowiki.org, checked 2026-12-04 (see [wiki_review.md](wiki_review.md), section 7). Code: `consumables.py`, `bosses.py`.

- **Tarots and spectrals with hand targets** act on the hand positions in `targets`. `up_to` cards take 1 to N selected cards. Enhancements replace any existing enhancement. The change is written back to the run's deck (`RunState.deck_cards`), so it lasts past the round. Hanged Man removes the cards from the run's deck for good.
- **Strength** wraps an Ace to a 2. **Death** copies the right card's rank, suit, enhancement, edition and seal onto the left card (the lower position).
- **Creation** (The Emperor, High Priestess, Fool) creates only what fits. A tarot used from a full slot frees its own slot first. The Fool recreates the last Tarot or Planet used, never itself.
- **Random destroy** spectrals (Familiar, Grim, Incantation, Immolate) need at least one card (Immolate: five). Cards they add are random enhanced cards (not Stone) and go into the run's deck.
- **Boss debuffs** are set when a card is drawn (`bosses.deal`), never stored in the run's deck. Suit bosses debuff one suit, The Plant the face cards, and The Pillar any card played earlier in the ante.
- **Face-down** cards (House, Fish, Wheel, Mark) only hide the card. They are not debuffed, and they score normally (the wiki does not say either way).
- **Void plays.** A play a blind forbids (The Psychic with a hand that is not five cards, The Eye's repeat, The Mouth's other types) is legal, scores nothing and uses the hand. This keeps every round playable.
- **Flint** halves chips and mult rounded up. **Tooth** costs $1 per card played. **Ox** fixes its hand at the start of the ante and sets money to $0 when that hand is played. **Arm** lowers the played hand's level by 1, not below 1.
- **Hook** discards two random cards before the refill; they are not discards. **Serpent** draws the larger of 3 and the normal refill after a play or discard.
- Decisions where the wiki is silent, and the open questions they leave, are in [mechanism_questions.md](mechanism_questions.md) (items R1 to R10 and the divergence table).

## 17. Engine rulings where the wiki is silent (moved from mechanism_questions.md)

These are answered: the engine does what is written here. Where an entry says the wiki is silent, that was true of the page when it was read (2026-12-05). Before relying on one, run `scripts/wiki.sh <Page>`; if the wiki now says something, the wiki wins and the entry and code should change. Rulings the owner made are marked **owner**. Ids (`Q`, `R`, `T`, `M4-`) are historical and stay, because code comments cite them.

#### Boss blinds and consumables

- **R1. Hand-target Tarots in the shop.** The engine offers none, since the shop has no hand. (Tarot_Card is silent.)
- **R3. The Flint.** Halves the played hand's level-adjusted base chips and mult, rounded up. The wiki gives only a level-1 example.
- **R4. Face-down cards.** Score normally. (The_Mark, The_Fish and others are silent.)
- **R5. Void plays and The Eye or The Mouth.** A forbidden play scores nothing, uses the hand, and still counts its type toward the restriction.
- **R6. The Hook's order.** Discards two random cards before the refill. The wiki gives no order. Its discards count as discards for jokers (Ramen, Burnt Joker, Trading Card, Purple Seals) but do not use `discards_left`.
- **R7. The Pillar with copies and changes.** The "played this ante" mark is kept in `RunState.ante_played` as card values, so identical copies share a debuff. The mark follows a card through rank, suit, edition and seal changes and is lost on an enhancement change (`consumables._set_hand`). Death gives the converted card the source's mark and debuff, in both directions; Cryptid's and DNA's copies carry the mark (wiki, The_Pillar and Death).
- **R9. Death and debuffs.** The converted card is debuffed exactly when its source is. Other conversions leave the debuff to be derived again on the next draw.
- **R8. "Up to N" Tarots with no card selected.** The Hanged Man and similar need at least one selected card.
- **R11. The Magician, The Empress and The Hierophant with one card. Owner ruling (2026-12-06): 1 or 2 selected cards,** as in the game. Their pages say "Enhances 2 selected cards" and are silent on fewer. Death still needs exactly 2 (it converts one into the other). Set with `up_to: true` in `tarots.yaml`.
- **R10. Creating from a full slot.** The used consumable's own slot is freed first, so The Emperor and The High Priestess work from a full tray.
- **Q20. Purple Seal, several cards in one discard. Owner ruling: each sealed card gives its own Tarot,** while a consumable slot is free. The Purple Seal page names no limit, and the owner decided that one Tarot per sealed card is the natural reading. Implemented in `consumables.purple_seal_tarots`, for player discards and The Hook's. If slots run out, the remaining sealed cards give nothing.
- **Q28 and Q60 to Q65.** See the deferred list in [mechanism_questions.md](mechanism_questions.md).

#### Shop, packs and vouchers

- **Q30. Chances inside packs and Standard pack cards.** Uniform over ordinary cards; The Soul and Black Hole are a 0.3% roll per card, and cards do not repeat inside a pack without Showman (wiki). Standard cards use 40% enhancement, 20% seal, 20% edition (`shop.yaml`, from a fan guide, unverified).
- **Q31. Tarot and Planet Merchant weights.** The Shop page gives 9.6 and 32 but calls them "2X" and "4X", which does not match the base weight of 4. The code uses 9.6 and 32.
- **Q32. Overstock Plus restock.** After a bought random card, every empty random card slot is refilled. Packs and the voucher are not.
- **Q33. Illusion seals.** The wiki says seals are bugged in 1.0.1o and do not appear. Nothing is drawn (re-checked 2026-12-05; matches the code).
- **Q34. Upgraded vouchers.** Unlocks are tracked by `unlocks.py` and a profile file (`~/.balatro-lab/profile.json`, `BALATRO_PROFILE` overrides; none in tests, replay and sim). The wiki gives only the condition text, so these are rulings: shop spending counts buys, packs and rerolls; Tarots and Planets "from packs" count each pick; Max interest is a round where interest hit the cap; Palette is hand size 5 or less; "discover" counts Small, Big and every boss shown. `unlocks` lists progress, `unlocks all` unlocks everything.
- **Q35. Telescope with no hand played.** Forces no planet. Ties go to the higher hand in `HandType` order (the wiki settles the tie).
- **Q36. Hieroglyph and Petroglyph.** Lower the ante by 1, with no floor, so ante 0 and -1 are reachable as on the wiki. **Owner ruling (2026-12-06):** ante 0 and -1 use `antes.yaml` row 0 for blind targets (`blinds.target_chips` clamps at 0), and the same boss and tag pools as ante 1. The boss does not change on purchase. Hands per round never go below 1.
- **Q37. Observatory stacking.** Each held planet gives its own X1.5, applied at scoring stage 6.
- **Q38. Omen Globe and Telescope in packs.** Omen Globe rolls each Arcana card as Spectral at 20%. Telescope puts the most played hand's planet first in a Celestial pack.
- **Q39. Anaglyph's Double Tag.** Gained when a Boss Blind is won, before the final-ante win check.
- **Q63. Magic Trick weight.** Base Tarot weight (4), which matches the wiki's "as often as Planet or Tarot cards". The merchant vouchers do not change it (the page is silent).
- **Q64. Liquidation's sell values.** Half the discounted price, rounded down, minimum $1.

#### Tags (see [tags.md](tags.md))

- **T31. Top-up Tag** applies on gain.
- **T32. Voucher Tag** adds a voucher to the next shop at $0.
- **T33. Pack tags** add a free pack offer to the next shop, since packs open only in the shop phase.
- **T34. Orbital Tag** picks uniformly over all 12 hand types, including unplayed secret hands.
- **T35. Edition joker tags** are held until a shop has a base-edition joker. Rerolled jokers do not count.

#### Jokers

- **Q40. Matador on void plays.** Pays $8 per copy on a void play (settled by the wiki and implemented in `_void_money`). Other joker money is zero on a void play.
- **Q41. Matador's trigger list.** Only blinds marked `matador_compatible` in `blinds.yaml` trigger it. The Arm needs the hand at level 2 or higher. Verdant Leaf triggers until a joker is sold. A debuffing blind triggers it only when a debuffed card *scores*; a debuffed kicker does not (`bosses.matador_triggered` takes the scoring indices).
- **Q42. To the Moon.** Each live copy adds one more capped step of base interest. The wiki's table confirms that Seed Money's and Money Tree's raised caps apply to the extra too ($20 and $40 with To the Moon), which is what `economy.interest` does.
- **Q43. Mail-In Rebate and To Do List.** Drawn at round start only when owned, on the `mail_rank` and `to_do_list` streams keyed by ante and blind (the wiki names no stream). Mail-In Rebate weights ranks by the run's deck. To Do List picks like a Planet card: a secret hand only once played (`planet_unlocked`).
- **Q45. Gift Card.** Adds $1 of sell value to every joker and every consumable at round end (`RunState.consumable_sell_bonus`).
- **Q46. Trading Card.** The destroyed card leaves the run's deck and the round's discard pile. Two copies destroy one card.
- **Q47. Burnt Joker.** Evaluates the discard with default rules (Four Fingers and Smeared Joker do not apply). Debuffed cards count.
- **Q48. Cloud 9, Hack, Sock and Buskin and Stone cards.** Cloud 9 counts 9s that are not Stone cards. Hack and Sock and Buskin ignore Stone for rank.
- **Q50. Delayed Gratification** pays $2 per discard left at round end if no discard action was taken. The Hook's forced discards do not count as taken.
- **Q51. Joker rolls.** One seed per hook group from `effect/ante=N`. Each chance is keyed by slot, id, card position, repeat and event. A retrigger rolls again. A copy rolls with its own slot.
- **Q52 and Q53. Hiker and Midas Mask.** Hiker's +5 counts from the card's next scoring, each retrigger adds +5. Midas Mask acts after the card's own enhancement scores, and the Gold conversion is permanent in the run's deck.
- **Q54. Space Joker.** The level-up comes before the hand scores and persists.
- **Q55 and Q56. DNA and Certificate.** DNA's copy goes on top of the draw pile. Certificate's card goes to the hand and the run's deck, not the round's draw pile.
- **Q57. Random Tarots from jokers.** 8 Ball and Hallucination draw uniformly from all Tarots, only when a slot is free.
- **Q58. Ancient Joker and The Idol.** First pick at the first blind, then at each round end. The Idol picks from the deck's non-Stone cards. A copy reads its source's pick.
- **Q59. Credit Card, Showman, Oops! All 6s.** Passive flags on `PassiveMods`. Credit Card's -$20 floor is `shop.debt_floor`, applied to every purchase. Showman lifts the no-repeat rule in the shop, packs and joker creation (Wraith, Judgement, Riff-Raff). "Possession" means the jokers currently owned.
- **M4-31. The Hook and on-discard jokers.** Hook discards run `on_discard` once. **Updated 2026-12-05:** Trading Card now triggers on every Hook discard of exactly one card, as its page says. The earlier rule (Trading Card ignores forced discards) was a misreading and is removed.
- **M4-32. Scaling gains** apply after the hand: a scaling joker scores with its counter as it stood before the hand.
- **M4-33. Sixth Sense** resolves after the hand scores (the wiki agrees).
- **M4-34 and M4-35. Stand-in picks.** Sixth Sense, Seance and Riff-Raff draw from fixed pools on the group seed. Madness destroys, and Invisible Joker duplicates, the first eligible joker in slot order, as a stand-in for the random pick.
- **M4-36 to M4-42.** Obelisk, Ramen, Blueprint copies, Erosion (counts below the deck's own starting size, `RunState.deck_start_size`), Mr. Bones and Invisible Joker's copy: engine decisions recorded in the docstrings of `scaling_jokers.py`. Mr. Bones saves a lost round at 25% or more of the target and then destroys itself.
- **Q60b. Verdant Leaf and Marble Joker.** The Stone card Marble Joker adds at blind select is exempt from Verdant Leaf's debuff for that blind (`RoundState.verdant_exempt`); Certificate's card is not.
- **D10 and D11 (fixed 2026-12-06).** A Blueprint or Brainstorm that copies Diet Cola creates the Double Tag when sold (`special_jokers.after_sale`). Familiar, Grim, Incantation and Immolate feed `on_card_destroyed` like The Hanged Man and Glass breaks, so Canio counts face cards destroyed by them.
- **Wraith, Riff-Raff and Gros Michel (fixed 2026-12-06).** Wraith with every Rare owned (and no Showman) creates the plain Joker, as the wiki says. Created jokers (Wraith, Judgement, Soul, Riff-Raff) skip owned ones unless Showman is held; an empty pool gives the plain Joker. Gros Michel leaves the shop, pack and creation pools once it goes extinct (`RunState.gros_michel_extinct`), and Cavendish is in them only then. Selling or destroying Gros Michel any other way does not set the flag.
- **Glass Joker and Spectral destruction.** Glass destroyed by a Spectral card does not scale Glass Joker (a bug the wiki documents), but Canio still counts the face cards (`JokerContext.destroyed_by_spectral`).
- **Q13. Perkeo.** The copy is a Negative consumable: added with no room check, it gives one extra consumable slot while held (`RunState.consumable_negative`, `state.consumable_capacity`), and it sells for $5 more of base price (wiki, Negative).
- **Q16. Lucky Card.** Each roll (+20 Mult, $20) has its own stream keyed by ante and round. The wiki names no stream.
- **Q26, Q28, Q30 pack odds.** The Soul and Black Hole are a 0.3% roll per pack card (see Q30).
- **Q60. Verdant Leaf and destruction.** Only a sale lifts the debuff; destroying a joker does not (the wiki says "sold").
- **Q65. Illusion and Petroglyph unlocks** follow Q34.
- **Luchador and Chicot stacking.** Disabling is one boolean per blind, so extra copies add nothing and a second sale after the boss is already disabled does nothing (the wiki describes no stacking).
- **Glass Card held or discarded.** Breaking happens only to a scored Glass card (the Glass_cards page: "after all scoring is finished"). A held or discarded one never breaks.
- **Q44. Seltzer.** Removed in `on_hand_resolved`, right after the 10th hand. (An earlier note that it waited for round end is obsolete.)
- **Q62. Cerulean Bell** draws its forced card from the `cerulean_bell` stream.
- **Q-pick streams.** Consumable and joker random picks use named streams (`wheel_hit`, `judgement_rarity`, `wraith_joker`, `soul_joker`, `ankh_copy`, `hex_recipient`, `ectoplasm_joker`, ...). Their names are the engine's choice; the wiki names none. Look them up in `consumables.py`.
