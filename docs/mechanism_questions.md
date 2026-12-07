# Open items and wiki divergences

Only things that are **not settled** live here: places where the engine differs from the wiki, and decisions waiting on data. Everything answered is in [design.md](design.md) (section 13 for owner and wiki rulings, section 17 for rulings where the wiki is silent). When an item below is fixed or decided, move it to design.md and delete it here.

**The wiki ([balatrowiki.org](https://balatrowiki.org)) is the source of truth for how Balatro works, and is always read live, not copied.** Run `scripts/wiki.sh <Page>` to print a page's current wikitext (for example `scripts/wiki.sh Castle`). Docs record only divergences and rulings, so they cannot drift from the wiki. A "wiki silent" ruling is a claim about one reading of the page; recheck it with the script, including after implementing a change.

Entry ids (`D`, `Q`, `R`, `T`, `M4-`) are historical question numbers, kept so code comments resolve.

## Divergences: the engine differs from the wiki

Fix these when convenient. "Page" is the wiki page to read first.

None open. When one is found, add a row:

| Id | Engine now | What the wiki says | Page |
|---|---|---|---|

Checked against raw wiki text on 2026-12-05 and **no longer divergent** (D2 to D8, D10, D11 and D12 were fixed 2026-12-06 and moved to design.md section 17): Castle (weighted draw by suit composition is in `engine._castle_suit`), Seltzer (removed after the 10th hand), The Serpent (the hand may grow past its size), Trading Card with The Hook (fixed 2026-12-05, see M4-31), Hieroglyph's boss (unchanged on purchase).

## Not planned

- **Challenge decks** (Typecast and others) are out of scope (owner, 2026-12-06).
- **Deck and stake unlock gating (Q29).** Every deck and stake stays selectable (owner, 2026-12-06). `decks.yaml` and `stakes.yaml` keep the unlock text as data only. Voucher unlocks are tracked (Q34).

Nothing else is open. Every other earlier deferred item was fixed or ruled on; see design.md section 17.
