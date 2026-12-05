# Skip blinds and tags

**Implementation status (2026-12-05).** All 24 tags in `tags.yaml` are applied in code (`tags.IMPLEMENTED_EFFECTS`), so the loader reports no tag warnings. When each one applies:

- **On gain** (`gain_tag`): Economy, Speed, Handy, Garbage, Boss Tag, Top-up (up to 2 Common Jokers, with room; drawn like shop jokers), Orbital (one random poker hand, all 12 types, gains 3 levels).
- **Held, then applied later**: Double (copies the next tag gained, then is used up); Juggle (+3 hand size at the next round start); Investment (paid at the next boss win).
- **At shop entry** (`tags.enter_shop`, called on entering SHOP): Coupon (the shop's random cards and packs are free, not vouchers); D6 (the first reroll costs $0, later rerolls rise as usual); Voucher (one extra free voucher, kept through rerolls); the pack tags (one free pack of its kind, kept through rerolls): Standard (Mega Standard), Charm (Mega Arcana), Meteor (Mega Celestial), Buffoon (Mega Buffoon), Ethereal (Spectral Pack, normal size); Uncommon and Rare (a free joker of that rarity in the first random slot, replaced by a reroll); Negative, Foil, Holographic and Polychrome (the first base-edition joker in the shop becomes that edition and is free).
- A shop tag that cannot apply to the shop stays held for a later one: a joker tag needs an implemented fresh-profile joker of its rarity (the shop's pool), and an edition tag needs an implemented base-edition joker in the shop. At 2026-12-05 the registry has no implemented uncommon or start-unlocked rare joker, so Uncommon and Rare wait.

Not applied: nothing. Unlock conditions for tags are not checked.

Entry points for other effects: `gain_tag` is the only way to take a tag. Diet Cola and Anaglyph (M7) should call `gain_tag(state, store, "double_tag")` when they create a Double Tag.

**Decisions (2026-12-05).** Top-up is applied on gain, as the effect text says, not in the next shop as the roadmap line said. Voucher Tag's voucher is free. Pack tags add a free pack to the next shop, because packs open only in SHOP (the engine has no other pack phase). Orbital's random hand is drawn from all 12 types. Open questions are in [mechanism_questions.md](mechanism_questions.md) (items 31 to 35).

Reference for skipping the Small and Big Blinds and the 24 tags you get for it, taken from balatrowiki.org ([Skip](https://balatrowiki.org/w/Skip), [Tags](https://balatrowiki.org/w/Tags), [Blinds and Antes](https://balatrowiki.org/w/Blinds_and_Antes)), fetched 2026-12-04. The local data file for tags is not written yet (see [design.md](design.md), where `tags.yaml` is listed as a stub). Boss blinds are in [boss_blinds.md](boss_blinds.md).

## 1. Skipping a blind

- Only the **Small Blind** and **Big Blind** can be skipped. Boss Blinds must always be played.
- Skipping bypasses that blind's scoring phase, and the shop you would normally get after beating it.
- You receive one of the 24 tags, shown next to the Skip Blind button. The tag is chosen the same way as any other tag (each has the same chance, see section 3).
- You also give up that blind's reward money ($3 for the Small Blind, $4 for the Big Blind) and the interest that money would earn.

### Is it worth skipping?

The wiki's advice is that skipping is generally ill-advised. Skipping costs:

- the money from interest and from the blind reward,
- extra hands and discards for the round,
- the shop visit after the blind,
- scaling for Jokers and hand levels, and deck fixing.

It is especially costly on Gold Stake, where economy and shop visits matter most.

Skipping can still be worth it when:

- a Joker such as Loyalty Card is set to trigger on the first (or second) hand played,
- a Joker with Perishable would be debuffed if you do not skip the Small or Big Blind,
- you want a specific tag, such as Negative or Investment, to pair with a build,
- you have Throwback (it gains X0.25 for each skipped blind, so it scales even if you pick it up later).

Jokers that lose value over time (Turtle Bean, Ice Cream, Ramen, Popcorn) gain from skipping, because they cannot lose value without a blind being played.

### Deck and Joker synergies

- **Anaglyph Deck**: gives a Double Tag after defeating each Boss Blind, which copies a skip tag you take. Skipping is the only way to use its upside.
- **Painted, Blast Off, Cruelty**: reduce Joker slots. The Negative Tag helps get more Jokers.
- **Diet Cola** (Joker): makes a Double Tag. The Double Tag only takes effect when you next pick a different tag, so a blind still has to be skipped to use it.
- **Throwback** (Joker): scales with each skipped blind.

## 2. Tag availability

- Each tag has the same chance to appear. A tag can appear several times in one run, and even in the same Ante.
- Only 15 of the 24 tags can appear in Ante 1 (and any Ante below 1). The "Ante" column below shows which ones.
- Five tags have a hidden unlock. Rare Tag needs Blueprint to be discovered. Negative, Foil, Holographic and Polychrome Tags need their respective edition discovered.
- Tags can also come from outside skipping: Diet Cola creates a Double Tag, and the Anaglyph Deck gives one after each Boss Blind.

### Stacking

- You can hold several tags at once. Each one triggers in order from the oldest to the newest.
- In the UI, the newest tag is shown at the top of the stack.

## 3. The 24 tags

"Ante" is the first Ante the tag can appear in. "Any" means Ante 1 or later.

| Tag | Effect | Ante |
|---|---|---|
| Uncommon Tag | Shop has a free Uncommon Joker. | Any |
| Rare Tag | Shop has a free Rare Joker. | Any |
| Negative Tag | The next base-edition shop Joker is free and becomes Negative. | 2+ |
| Foil Tag | The next base-edition shop Joker is free and becomes Foil. | Any |
| Holographic Tag | The next base-edition shop Joker is free and becomes Holographic. | Any |
| Polychrome Tag | The next base-edition shop Joker is free and becomes Polychrome. | Any |
| Investment Tag | After defeating the Boss Blind, gain $25. | Any |
| Voucher Tag | Adds one Voucher to the next shop. | Any |
| Boss Tag | Rerolls the Boss Blind. | Any |
| Standard Tag | Gives a free Mega Standard Pack. | 2+ |
| Charm Tag | Gives a free Mega Arcana Pack. | Any |
| Meteor Tag | Gives a free Mega Celestial Pack. | 2+ |
| Buffoon Tag | Gives a free Mega Buffoon Pack. | 2+ |
| Handy Tag | Gives $1 per hand played this run. (Gives $0 if you have played none.) | 2+ |
| Garbage Tag | Gives $1 per unused discard this run. (Gives $0 if none are unused.) | 2+ |
| Ethereal Tag | Gives a free Spectral Pack. | 2+ |
| Coupon Tag | Initial cards and booster packs in the next shop are free. | Any |
| Double Tag | Gives a copy of the next selected tag. Double Tag itself is excluded. | Any |
| Juggle Tag | +3 hand size next round. | Any |
| D6 Tag | Rerolls in the next shop start at $0. | Any |
| Top-up Tag | Creates up to 2 Common Jokers (must have room). | 2+ |
| Speed Tag | Gives $5 per skipped blind this run. | Any |
| Orbital Tag | Upgrades a poker hand by 3 levels. | 2+ |
| Economy Tag | Doubles your money (maximum gain $40). | Any |

Ante 1 cannot show the 9 tags marked 2+: Negative, Standard, Meteor, Buffoon, Handy, Garbage, Ethereal, Top-up and Orbital. The wiki notes that Handy Tag is the default when no tags are available, which does not happen in a normal game.

Tags with a "per" effect (Handy, Garbage, Speed) count over the whole run, not one round, so they grow the longer you play or skip. Handy and Garbage show $0 when nothing has built up.

## 4. Tag change history (from the wiki)

- **1.0.1f**: Uncommon, Rare, Negative, Polychrome, Holographic and Foil Tags make the Joker in the shop free. Investment Tag went from $15 to $25.
- **0.9.3i-DEMO**: Handy Tag changed from "+3 hands this round" to "$1 per hand played this run". Garbage Tag changed from "+3 discards this round" to "$1 per unused discard this run".
- **0.9.3b-DEMO**: Rare, Negative, Polychrome, Holographic and Foil Tags lost their chance roll and became guaranteed.
- **0.8.8**: Negative, Foil, Holographic and Polychrome odds went up. Handy and Garbage went from 2 to 3 per use. Gold Seal and Enhanced Tags create $1 cards in the shop.
- **0.8.7**: Tags were added, with 15 tags at first.

Some early versions had skip rewards that could fail (for example a Rare or Edition tag that only sometimes triggered). These were made guaranteed before release.
