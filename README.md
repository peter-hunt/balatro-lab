# balatro-lab

A Python simulator of [Balatro](https://www.playbalatro.com/) for learning and experimenting with machine-learning models: encodings, architectures, model size, and training methods.

**Status:** the simulator is feature-complete for a single run from the first blind to the final ante: hand evaluation, scoring, blind select (skip, boss draw and rerolls), round-end money, the shop (offers, rerolls, buying, selling, vouchers), booster packs, all 150 base-game jokers, 22 tarots and 18 spectrals, 24 tags and every boss blind. `make check` passes and the content validator reports no warnings. Known gaps: the Blue Seal has no code, upgraded vouchers and stake or deck unlocks (no profile yet), the odds inside Arcana, Celestial and Spectral packs, and save or resume of a run. [docs/mechanism_questions.md](docs/mechanism_questions.md) lists where the engine differs from the wiki. See [docs/roadmap.md](docs/roadmap.md) for what is left and [docs/design.md](docs/design.md) for the design.

**Scope:** the Balatro simulator comes first. The RL environment (`src/balatro/rl/`) and the `sim` policies exist and are tested, but ML work is deferred and not being extended. The wiki ([balatrowiki.org](https://balatrowiki.org)) is the source of truth for the rules.

## Goals

- A faithful, deterministic, seedable game engine that stays free of ML dependencies.
- Game content stored as YAML data, not code.
- A thin RL environment on top of the engine, with swappable encoders and agents.

## Layout

```
src/balatro/
  __main__.py     `python -m balatro` entry point
  cli/            the command-line front end: session.py (state and parsing), commands.py
                  (REPL handlers), render.py (text output), sim.py (sim), app.py (REPL,
                  replay, validate-content, main)
  engine.py       step, round end, the action handlers (re-exports new_run, legal_actions)
  run_setup.py    new_run, start_round, per-round random picks
  legal.py        legal_actions: every complete action valid now
  joker_events.py joker hook plumbing: build the context, fire hooks, apply the result
  state.py        RunState, RoundState, RunRules, PackState
  actions.py      action types (positional, atomic selections)
  cards.py        Card, Deck
  hands.py        hand evaluation with EvalRules (Four Fingers, Shortcut, Smeared)
  scoring.py      sequential per-card scoring, then jokers
  jokers.py       JokerBase, effect hooks, registry (`joker` implemented)
  blinds.py       blind targets
  decks.py        deck rules, deck card builds, Green's round-end money
  shop.py, packs.py, vouchers.py   shop offers and prices, booster packs, vouchers (see docs/shop.md)
  rng.py          purpose-keyed, counter-based streams from one root seed
  enums.py        Suit, Rank, HandType, Phase, ...
  content/        YAML loader, validation, dataclass records, ContentStore
  data/           game content (YAML)
  vendor/         third-party code copied in unmodified (see below)
tests/            pytest suite
docs/design.md    design decisions, content plan, open questions
```

## Setup

Requires Python 3.11 or newer, installed as the normal (global) interpreter. No virtual environment is used. The only runtime dependency is PyYAML; pytest, ruff and mypy are for development.

```bash
python3 -m pip install -e . pytest ruff mypy types-PyYAML
```

This puts the `balatro` command on your path. The project is local and single-user; pin dependency versions yourself when a training run needs to be reproduced.

With `make` (the Makefile uses the normal Python, `PY=python3` by default):

```bash
make install        # install the package and the dev tools
make run            # play: the REPL (no install needed; imports from src/)
make run ARGS="sim --seeds 100"   # any balatro command, e.g. sim, replay, validate-content
make start          # install, then run
```

Check the install by running the tests:

```bash
python3 -m pytest
```

Then check the content files load:

```bash
balatro validate-content
```

`validate-content` exits 0 when the content is valid. Errors (bad references, unknown fields, duplicate keys) stop the load. Effect keys with no code yet are printed as warnings, which is expected.

## Running the CLI

After `pip install -e .`, the `balatro` command is on your path. You can also run it as `python3 -m balatro` from the project folder, without installing the command.

### Interactive play (REPL)

Start the REPL with no arguments:

```bash
balatro
```

Then start a run with a seed and play it:

```text
balatro> new 42
balatro> legal          # numbered list of every legal action
balatro> do 0          # take action 0 from that list
balatro> play 1 3 5    # play the cards at hand positions 1, 3 and 5
balatro> discard 2     # discard position 2
balatro> state         # the run, as text (also: list, ls)
balatro> joker         # your jokers, with edition and stickers
balatro> state json    # the same, as JSON
balatro> score AH KH QH JH 10H   # score a hand on its own
balatro> help          # all commands
balatro> exit
```

Hand positions count from 1 and are shown by `state`. `play` and `discard` take up to 5 positions. Positions are re-read after every action, so check `state` or `legal` before each move.

| Command | What it does |
|---|---|
| `new <seed> [deck]` | Start a run, with an optional deck id (see `decks`). Without one, the base rules. Replaces the current one. |
| `decks` | List the 15 decks: id, name, effect and unlock condition. |
| `legal` | List legal actions, numbered. Take one with `do <n>`. |
| `do <n>` | Take legal action `n`. |
| `play <i> [i...]`, `discard <i> [i...]` | Play or discard cards at hand positions. |
| `select` | Play the upcoming blind. |
| `buy <slot>`, `reroll`, `leave` | Shop: buy an offer (a pack opens), reroll the random cards, leave the shop. |
| `sell [joker] <slot>`, `sell consumable <slot>` | Sell a joker (the default kind) or a consumable, in the shop. `sellconsumable <slot>` still works. |
| `open <slot>`, `pick <choice> [targets]`, `skip` | Booster packs. Planet, joker, tarot and spectral choices can be picked; tarots and spectrals that need hand cards are picked during a blind, not in the shop. Playing-card choices are shown but cannot be picked yet. |
| `use <slot> [targets]` | Use a consumable. Targets are hand positions, given during a blind. Tarots and spectrals that need jokers are shown but never legal. |
| `move joker <src> <dst>`, `move consumable <src> <dst>` | Reorder jokers or consumables. |
| `state [json]` | Show the run, laid out like the game. `list` and `ls` are the same. |
| `joker` | List your jokers with rarity, edition, stickers and effect text. |
| `inspect joker <slot>` | One joker in detail: shop price before and after discounts, sell price with its steps, scaling state and full text. |
| `inspect deck` | The whole run's deck by suit, with the draw pile, hand and discard counts during a blind. |
| `score <card> ...` | Preview a hand, e.g. `score AH KH QH JH 10H`: the hand type and points from its level and scoring cards only. Jokers, random effects and the step-by-step breakdown are left out, so the result is repeatable. Cards are rank then suit: `2`-`10`, `J`, `Q`, `K`, `A`; suits `S`, `H`, `C`, `D`. |
| `help`, `exit` | Help and quit. |

Errors (illegal moves, bad positions, unknown commands) print a message and keep the session going.

### Batch subcommands

Replay a script of commands. Blank lines and lines starting with `#` are skipped:

```bash
balatro replay path/to/script.txt
```

It prints a transcript: each command, prefixed with `> `, followed by its output. To check a script against a saved transcript, pass `--golden`:

```bash
balatro replay script.txt > golden.txt        # record
balatro replay script.txt --golden golden.txt # check; exits 1 with a diff on mismatch
```

Run many seeded games with a simple policy:

```bash
balatro sim --seeds 1000 --start-seed 0 --policy first
balatro sim --seeds 100 --policy random --json
```

`first` takes the first legal non-reorder action; `random` picks uniformly, seeded per run. Add `--deck <id>` to play every run with one deck (for example `--deck plasma`). The run loop spans antes, but the simple policies lose early and boss effects and most jokers are missing, so these results are not yet meaningful for strategy.

## Testing

```bash
make check      # lint, type check, tests, and content validation
```

Or the steps one at a time, with the same normal Python:

```bash
python3 -m pytest
python3 -m ruff check src tests
python3 -m mypy
balatro validate-content
```

Tests live in `tests/`. `tests/test_cli.py` covers the REPL commands, replay, and sim through the same engine the REPL uses. GitHub Actions (`.github/workflows/ci.yml`) runs the same checks on every push and pull request.

## Vendored code

`src/balatro/vendor/petercliengine/cliengine.py` is copied, unmodified, from the author's own [petercliengine](https://github.com/peterhunt/petercliengine) project (MIT, see `LICENSE.txt` beside it). It provides the command-line REPL engine: pattern matching, history, and readline. Changes are made upstream and then copied here again. Commit hashes are recorded in [src/balatro/vendor/README.md](src/balatro/vendor/README.md).

## Roadmap

The unbuilt features, with the order to build them, are in [docs/roadmap.md](docs/roadmap.md). The numbered list below is the high-level phase history.

1. **One blind:** hand evaluation, scoring, and a playable small blind. *Done.*
2. **Content:** YAML loading, validation, and cross-references. *Done.*
3. **CLI:** REPL on the vendored CLIEngine, `replay`, `sim` (first and random policies), `validate-content`. *Done; the `sim` greedy policy is still to do.*
4. **Economy:** shop actions, booster packs, blind select, multiple antes, and round payouts are in place (see docs/shop.md). Still to do: jokers, tags, and the rest in [docs/roadmap.md](docs/roadmap.md).
5. **Jokers:** one family at a time through the hooks.
6. **RL environment:** Gymnasium wrapper with action masks, then baselines.
