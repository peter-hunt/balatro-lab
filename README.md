# balatro-lab

> **Disclaimer.** This is an experimental, educational project. It is **not** a copy, port, crack or substitute for [Balatro](https://www.playbalatro.com/), and it is not meant to pirate the game in any shape or form. It contains no Balatro code, art, audio or other assets, and it is not affiliated with or endorsed by LocalThunk or Playstack. It is a from-scratch re-implementation of the rules, written from public documentation ([balatrowiki.org](https://balatrowiki.org)), to study game simulation and machine learning. **Please buy the original game and support LocalThunk:** [playbalatro.com](https://www.playbalatro.com/). "Balatro" and everything that belongs to the game are the property of their owners.

## License

The code is under the [MIT License](LICENSE). Use it for your own experiments as you like; keep the copyright notice, and if you build on this, please mention that it is based on [balatro-lab](https://github.com/peter-hunt/balatro-lab) by Peter Hunt. The vendored `petercliengine` is also MIT (its notice stays beside it). Game facts in `src/balatro/data/` come from the wiki, which is [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/); the docs paraphrase and do not copy wiki text. This is not legal advice.

## Goals

- A faithful, deterministic, seedable game engine that stays free of ML dependencies.
- Game content stored as YAML data, not code.
- A thin RL environment on top of the engine, with swappable encoders and agents.

## Layout

```
src/balatro/
  __main__.py     `python -m balatro` entry point
  cli/            the command-line front end: session.py (state and parsing), commands.py
                  (REPL handlers), render.py (text output), explain.py (why an action is
                  illegal), app.py (command table, dispatch, help, REPL, replay, main)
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
  joker_classes/  the joker behavior classes by family (flat, hand_type, per_card, round_end,
                  scaling, destruction, random, special); see its __init__.py
  blinds.py       blind targets
  decks.py        deck rules, deck card builds, Green's round-end money
  shop.py, packs.py, vouchers.py   shop offers and prices, booster packs, vouchers (see docs/shop.md)
  rng.py          purpose-keyed, counter-based streams from one root seed
  enums.py        Suit, Rank, HandType, Phase, ...
  content/        YAML loader, validation, dataclass records, ContentStore
  data/           game content (YAML)
  rl/             the ML side, kept apart: policies, sim, encoder, codec, Gymnasium env,
                  `balatro-ml` (nothing outside this folder imports it)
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
make run ARGS="replay script.txt"  # any balatro command: repl, replay, validate-content
make sim ARGS="--seeds 100"        # the ML side's batch runs (balatro-ml sim)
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
balatro> do 1          # take action 1 from that list
balatro> play 1 3 5    # play the cards at hand positions 1, 3 and 5
balatro> discard 2     # discard position 2
balatro> state         # the run, as text (also: list, ls)
balatro> joker         # your jokers, with edition and stickers
balatro> state json    # the same, as JSON
balatro> score AH KH QH JH 10H   # score a hand on its own
balatro> help          # all commands
balatro> exit
```

Hand positions count from 1 and are shown under the cards by `state`. The held cards are sorted by rank by default (`sort suit`, `sort off`; `off` keeps the deal order and new cards fill the slots of played ones). `play` and `discard` take up to 5 positions. Positions are re-read after every action, so check `state` or `legal` before each move.

Typing less:

- Short names: `p` play, `d` discard, `u` use, `b` buy, `s` sell, `r` reroll, `l` leave, `pk` pick, `sel`/`enter` select, `st`/`ls` state, `v` view, `cons` consumables, `diff` difficulty, `h` hands, `?` help.
- Any unique start of a command works (`disc 1` is `discard 1`). An ambiguous one lists the candidates.
- With a booster pack open, a number alone picks: `2 1 3` is `pick 2 1 3` (choice 2, on hand cards 1 and 3).
- `quickbuy on` makes a number alone buy that shop slot. It is off by default, since it spends money.
- `sell`, `move` and `view` take `j` and `c` for joker and consumable: `sell c 1`, `move j 1 3`.
- Tab completes command names and words such as `joker`, deck and stake names.
- Each screen ends with its controls and their short names: the blind (on entering it and in `state`), blind select, the shop and an open pack. `help` groups every command by when it is used; `undo` and `quickbuy` are under Lab, since the game has neither.

| Command | What it does |
|---|---|
| `new [seed] [deck] [stake]` | Start a run (random seed if omitted). Deck before stake: `new 42 red white`, `new 42 - gold`. Replaces the current run. |
| `difficulty` (`diff`) | Every deck and stake `new` can start with, by the id you type. All of them can be chosen; unlock conditions are not tracked. (`decks` and `stakes` still work.) |
| `undo` | Take back the last action, repeatedly. A lab tool for trying lines, not a game rule; the seeded randomness replays the same way. |
| `legal` | List legal actions, numbered. Take one with `do <n>`. |
| `do <n>` | Take legal action `n`. |
| `play <i> [i...]`, `discard <i> [i...]` | Play or discard cards at hand positions. A play scores and triggers its cards in the order typed (`play 3 1` scores card 3 first). |
| `sort [rank\|suit\|off]` | Order the held cards. No argument shows the mode. The engine never sorts, so training runs are unaffected. |
| `select`, `skip` | Play the upcoming blind, or skip a small or big blind for its tag. |
| `buy <slot>`, `reroll`, `leave` | Shop: buy an offer (a pack opens), reroll the random cards, `leave` ends shopping and goes to the next blind. Before a boss blind, `reroll` rerolls the boss (Director's Cut, Retcon). |
| `sell <slot>`, `sell c <slot>` | Sell a joker (the default) or a consumable. |
| `open <slot>`, `pick <choice> [targets]`, `skip` | Booster packs. The pack lists each choice with what it does and how many target cards it takes; an open pack must be picked from or skipped before anything else. |
| `use <slot> [targets]` | Use a consumable. Targets are hand positions, so tarots and spectrals that act on cards are used during a blind. |
| `move j\|c <src> <dst>` | Reorder jokers or consumables. |
| `state [json]` | Show the run, laid out like the game. `list` and `ls` are the same. |
| `joker` | List your jokers with rarity, edition, stickers and effect text. |
| `consumables` (`cons`) | List your consumables with their text and the cards each needs. |
| `deck [all]` | Your playing cards by suit, with their modifiers. During a blind: the cards left to draw (`deck all`: the whole deck, with draw pile, hand and discard counts). Outside a blind: the whole deck. |
| `view j\|c <slot>` | One joker (prices, sell price with its steps, scaling state, full text) or one consumable (text and targets). |
| `view shop <slot>`, `view pack <choice>`, `view card <pos>` | One shop offer, pack choice, or card in hand (its enhancement, edition and seal, with what each does). |
| `view deck` | Same as `deck all`. (`inspect` and `i` still work as old spellings of `view`.) |
| `unlocks [all\|reset]` | Progress toward each upgraded voucher, kept in `~/.balatro-lab/profile.json` between runs (set `BALATRO_PROFILE` to move it). `unlocks all` unlocks them all for testing. |
| `hands` | Every poker hand with its level, chips, mult and times played. Secret hands show `???` until you play one. |
| `score <pos> ...`, `score <card> ...` | Preview a hand without playing it: hand positions during a blind (`score 1 3 5`), or cards such as `score AH KH QH JH 10H`. The hand type and points from its level and scoring cards only; jokers and random effects are left out, so the result is repeatable. Cards are rank then suit: `2`-`10`, `J`, `Q`, `K`, `A`; suits `S`, `H`, `C`, `D`. |
| `help [command]`, `repeat`, `exit` | Grouped command list, or one command's usage; repeat the last command (`!!`); quit. |

A one-line status (money, hands, discards, ante, round) heads the output of every command that changes the run, and of `state`. Errors say what is wrong (an empty slot, the price, how many target cards a tarot needs, that the run is over) and keep the session going. The old spellings `sellconsumable`, `skipblind` and `rerollboss` still work for existing scripts.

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

Run many seeded games with a simple policy (the ML side, separate command `balatro-ml`, also `python -m balatro.rl` or `make sim`):

```bash
balatro-ml sim --seeds 1000 --start-seed 0 --policy first
balatro-ml sim --seeds 100 --policy random --json
```

`first` takes the first legal non-reorder action; `random` picks uniformly, seeded per run; `greedy` plays the best-scoring hand it can find and buys what it can afford. Add `--deck <id>` to play every run with one deck (for example `--deck plasma`). All content is implemented, but these policies lose early (greedy rarely passes ante 6), so the results are a smoke test, not a strategy benchmark.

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

Tests live in `tests/`. `tests/test_cli.py` covers the REPL commands, and replay through the same engine the REPL uses. GitHub Actions (`.github/workflows/ci.yml`) runs the same checks on every push and pull request.

## Vendored code

`src/balatro/vendor/petercliengine/cliengine.py` is copied, unmodified, from the author's own [petercliengine](https://github.com/peterhunt/petercliengine) project (MIT, see `LICENSE.txt` beside it). It provides the command-line REPL engine: pattern matching, history, and readline. Changes are made upstream and then copied here again. Commit hashes are recorded in [src/balatro/vendor/README.md](src/balatro/vendor/README.md).

## Roadmap

The unbuilt features, with the order to build them, are in [docs/roadmap.md](docs/roadmap.md). The numbered list below is the high-level phase history.

1. **One blind:** hand evaluation, scoring, and a playable small blind. *Done.*
2. **Content:** YAML loading, validation, and cross-references. *Done.*
3. **CLI:** REPL on the vendored CLIEngine, `replay`, `validate-content`; the `sim` command now lives with the ML side as `balatro-ml sim`. *Done.*
4. **Economy:** shop actions, booster packs, blind select, multiple antes, and round payouts are in place (see docs/shop.md). Still to do: jokers, tags, and the rest in [docs/roadmap.md](docs/roadmap.md).
5. **Jokers:** one family at a time through the hooks.
6. **RL environment:** Gymnasium wrapper with action masks, then baselines.
