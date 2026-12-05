# Wiki review: local data and design questions

> **Snapshot from 2026-12-03 to 2026-12-04.** It records what was checked then and is not kept up to date. Where it disagrees with the wiki or with the code, the wiki and the code win. Later divergences and rulings are in [mechanism_questions.md](mechanism_questions.md).

Checked against balatrowiki.org on 2026-12-03, using the wiki's MediaWiki API (wikitext of each page). This file records what was verified, which design questions the wiki resolves, the edge cases and connections it describes, and what still needs a decision. It does not change any YAML data: no numeric value in `src/balatro/data/` disagreed with the wiki.

Numbers are references to [design.md](design.md) (`§`) and [mechanism_questions.md](mechanism_questions.md) (`Q`).

## 1. Local data check

| File | Entries | Result |
|---|---|---|
| `hands.yaml` | 12 hands | All base chips/mult match the wiki. The per-level increments match the Planet card values (for example Pair +15/+1, Flush House +40/+4, Flush Five +50/+3). |
| `planets.yaml` | 12 planets | Each planet links to the right hand, as the wiki lists it. |
| `blinds.yaml` | 30 blinds | Score multiplier, minimum ante, reward, Matador compatibility and showdown flag all match the wiki's blind infoboxes. Descriptions match except for trailing periods. |
| `antes.yaml`, antes 0 to 8 | 9 rows x 3 columns | All values match the wiki's ante history (for example Green Ante 2 = 900, Purple Ante 2 = 1000, after the 1.0.1f update). |
| `antes.yaml`, antes 9 to 13 | Endless | Values match the wiki's formula only if the result is truncated to 2 significant figures. The wiki says "rounded". See D5. |
| `stakes.yaml` | 8 stakes | Names, order, and descriptions match. The deck unlocks match the deck pages, but the wording "winning on this stake" should be "winning on this stake or harder". |
| `jokers.yaml` | 150 jokers | Rarity, cost, and copyability match the wiki's joker infoboxes for all 150. The 29 uncopyable jokers are the same set. Legendary jokers have a null cost in local data. The wiki shows 20, labelled "cannot be found in shop", which is consistent. |
| `tarots.yaml` | 22 | Target counts match the wiki text for every card. |
| `spectrals.yaml` | 18 | Target counts match the wiki text for every card. |
| `enhancements.yaml` | 8 | Bonus +30, Mult +4, Wild, Glass X2 with a 1 in 4 break chance, Steel X1.5 held, Stone +50, Gold $3 held at round end, and Lucky 1 in 5 for +20 Mult / 1 in 15 for $20 all match. |
| `editions.yaml` | 5 | Foil +50 chips, Holographic +10 mult, Polychrome X1.5 match. Negative adds +1 slot and +$5 to the shop price, as the wiki describes. The shop and sell cost table on the wiki is a template and was not captured, so the cost_* numbers are not verified. |
| `seals.yaml` | 4 | Gold $3 when scored, Red retrigger once, Blue planet on the final hand when held, Purple Tarot on discard. Match the wiki's descriptions. |
| `stickers.yaml` | 3 | Eternal from Black, Perishable from Orange (debuffed after 5 rounds), Rental from Gold ($3 per round, sets the price to $1). Match the wiki. The excluded-joker lists come from a template that was not expanded, so they are plausible but not verified. |
| `vouchers.json` (now `data/vouchers.yaml`) | 16 pairs (32 vouchers) | Every base and upgraded effect text and unlock requirement matches the wiki. |
| `rules.yaml` | starting values | All verified against the dedicated pages: hands 4, joker slots 5, hand size 8, discards 3, $4 starting money, 2 consumable slots, max ante 8. |

Not compared yet: `tags` (no local file), booster packs (no local file), and the ante-table template.

## 2. Edge cases from the wiki, by area

### Scoring order (confirms §10, corrects §12)

The wiki's activation sequence ("Guide: Activation Sequence") is the reference:

1. Boss blind effects.
2. "On played" jokers, before scoring (for example Green Joker's scaling, DNA, To Do List).
3. Scoring cards, left to right. For each card: base chips, then enhancement, then seal, then edition, then "on scored" jokers left to right. Each retrigger repeats all of this.
4. Held-in-hand cards, left to right: Steel, then "on held" jokers (Raised Fist, Shoot the Moon, Baron). Retriggers repeat this.
5. Joker editions and "independent" jokers, left to right: Foil and Holographic on jokers, independent jokers (Fortune Teller, The Duo, Blackboard), jokers that depend on other jokers (Baseball Card), then Polychrome on jokers.
6. Consumable effects, such as Observatory's 1.5x on planets.
7. Plasma Deck balancing of chips and mult.

`§12` currently runs scoring cards, then "per-hand jokers", then held cards. The wiki puts independent jokers after held cards, and it has an on-played stage that §12 lacks. This matters: Steel's X1.5 multiplies before a Joker's +4 is added, so the order changes the score. See D1.

Card modifiers on a played card follow enhancement, then seal, then edition. §12 puts the edition before the Gold seal money. This only changes when money is paid, not the score.

Each retrigger repeats the whole sequence for that card, including its on-scored jokers. This confirms `Q2` for per-card jokers. Mime repeats the held-in-hand sequence, including on-held jokers such as Baron.

### Retriggers

- A Red Seal, Hack, Dusk, Seltzer, Sock and Buskin, Hanging Chad, and Mime never retrigger a Red Seal a second time. A Red Seal 3 played with Hack scores 3 times: initial, Hack, and the Red Seal. This matches §13.
- Hack retriggers only scoring 2s, 3s, 4s, and 5s. Not held cards.
- Sock and Buskin retriggers scoring face cards only. Not held cards.
- Hanging Chad retriggers the first scoring card twice. With a Red Seal on that card it scores 4 times in total.
- Dusk retriggers all played cards in the final hand of the round.
- Seltzer retriggers for 10 hands. The 10th hand is retriggered, then Seltzer is removed.
- Mime retriggers held-in-hand effects (Gold, Steel, Blue seal, and on-held jokers such as Baron). It does not retrigger Red Seals.
- Gold and Blue seals can be reactivated by jokers. Money from Gold seal retriggers adds $3 each time, as §13 says.

### Copying (Blueprint and Brainstorm, §10)

- The 29 uncopyable jokers match the wiki's per-joker data exactly. Four Fingers, Shortcut, Splash, Pareidolia, and Smeared Joker are all in the set. This resolves `Q4` (no passive rule joker can be copied).
- Blueprint does not copy: end-of-round effects (Golden Joker), debuffed jokers, edition effects, sticker effects, card destruction (Trading Card), passive effects (Chicot, Pareidolia), or changes to hands, discards, or hand size. It copies a scaling joker's current value only.
- Brainstorm copies the leftmost joker. If Blueprint is leftmost, Brainstorm copies what Blueprint copies (`Q5`, consistent with §10). Brainstorm leftmost does nothing.
- Brainstorm follows the joker order as it stands. Reordering is allowed outside scoring, so a move changes the copy immediately. The order cannot change during one hand's scoring. (Decided 2026-12-05.)
- Madness is copyable (its infobox says so). Whether a copied Madness destroys a joker is not stated. See open questions.

### Jokers that destroy or create

- **Madness** (`Q10`): gains X0.5 when a Small or Big Blind is selected, then destroys one random other joker. It cannot destroy itself. It can destroy other copies of Madness. If Eternal and non-Eternal jokers are both present, it always picks a non-Eternal one. With only Eternal jokers, it still gains X0.5 but destroys nothing. It does not destroy on a Boss Blind.
- **Ceremonial Dagger** (`Q11`): when a blind is selected, it destroys the joker immediately to its right and gains Mult equal to twice that joker's sell value. If it is rightmost, or the joker to its right is Eternal, nothing is destroyed and no Mult is gained. Because destruction happens at blind selection, jokers can be reordered during the blind. It can destroy a copier such as Blueprint. Gaining Mult from a copier's sell value is an inference from the text.
- **Riff-Raff** (`Q13`): creates up to two Common jokers at blind selection, only if there is room. With no room it creates nothing, except in the cases below. It can create undiscovered jokers. It creates jokers without in-run stickers on high stakes (Rental is not applied). With Showman, it can create another Riff-Raff.
  - If all slots are full at blind selection, and Ceremonial Dagger destroys a joker to the right of Riff-Raff, Riff-Raff creates one more joker.
  - If all slots are full, and Ceremonial Dagger or Madness destroys a Negative joker, Riff-Raff creates a non-Negative joker.
  - It can create Cavendish once Gros Michel has been destroyed in the run.
- **Campfire** (`Q12`): gains X0.25 per sold joker, consumable, Tarot, Planet or Spectral card. Destroying a card through Hex or Ceremonial Dagger does not count. It resets to X1 after defeating a Boss Blind. Whether Chicot stops that reset is not stated; the reset still happens on the defeat, since Chicot only disables effects. Treat that as an inference until confirmed.
- **Gros Michel**: 1 in 6 chance at the end of each round to destroy itself. Cavendish is unlocked by this destruction in the run.
- **Invisible Joker**: after two rounds, sells to copy a random joker in the inventory. The copy keeps scaling, edition and stickers, except that Negative is removed. Copying a second Invisible Joker resets its counter to 0/2.
- **Perkeo** (`Q13` in mechanism questions): when leaving the shop, creates a Negative copy of a random held consumable. It cannot copy The Soul or Black Hole. The Negative copy adds a consumable slot, so it always fits.

### Scaling and state

- **Green Joker**: starts at +0 and never goes below +0. Gains +1 per hand played and loses -1 per discard. Answers `Q9` (floor at 0).
- **Ramen**: starts at X2, loses X0.01 per card discarded (including Hook discards), and never goes below X1. It destroys itself after 100 cards discarded in total. The design's note "Ramen floors at 0" is wrong. See D2.
- **Ride the Bus**: gains +1 for each hand played with no scoring face card. Resets when a scoring face card is played. Debuffed face cards do not count. Under Pareidolia, every card is a face card, so Ride the Bus resets on every hand. This answers `Q8`: Pareidolia counts. Vampire to its left removes Stone enhancements from face cards and resets it.
- **Obelisk**: +X0.2 for each hand that is not the most played hand. Resets to X1 when the most played hand is played. Royal Flush counts as Straight Flush here. It resets before the hand is scored.
- **Hologram**: gains X0.25 for each playing card added to the deck, whether or not it is kept.
- **Yorick** (`Q18`): gains +1 per 23 cards discarded. No per-round reset is mentioned, so the cumulative reading holds, but confirm.
- **Lucky Cat**: gains X0.25 each time a Lucky card triggers. A card that triggers both money and mult counts once.
- **Vampire**: removes enhancements from scored cards before their effects fire, and gains X0.1 per enhancement removed.
- **Hiker** (`Q15`): permanently adds +5 chips to each scored card, stacking. The bonus survives Hiker being sold, the suit change, and the enhancement change. This means a card needs a permanent bonus-chips field separate from its enhancement.
- **Midas Mask** (`Q15`): turns scoring face cards into Gold cards and overwrites other enhancements. Whether the change is permanent is not stated in the parts fetched. The design treats it as permanent (§13 Stone cards). Confirm.
- **Certificate** (`Q16`): at the start of each round, adds a card with a random rank, suit, and seal to hand. The card stays in the deck. The RNG stream is not stated.
- **Pareidolia** and **Splash** and **Four Fingers** and **Shortcut** and **Smeared Joker**: rule modifiers, all in the uncopyable set. Splash makes every played card count, and its extra cards also trigger seals, enhancements and joker effects. Four Fingers lets a Straight with a repeated rank score every card (2 3 4 5 5 scores all five). Shortcut allows one-rank gaps. Smeared Joker merges Hearts with Diamonds and Spades with Clubs for all suit checks.

### Round-based random (`Q17`)

- **Ancient Joker**: at the end of each round, a suit is chosen evenly from the three suits it is not currently using. The deck composition does not matter. Multiple Ancient Jokers share the same suit. Scores X1.5 per scoring card of that suit.
- **Mail-In Rebate**: each round, a random rank is chosen from the deck, weighted toward ranks that appear often. If the deck has no ranks (for example, all Stone cards), it defaults to Aces. All copies share the same rank.
- The Idol and Castle are not checked yet.

### Discards (`mechanism_questions` Q30)

| Joker | Fires | Notes |
|---|---|---|
| Faceless Joker | Once per discard action | Pays $5 when 3 or more face cards are discarded together. Debuffed face cards do not count. |
| Trading Card | Once per blind, on the first discard action | Only a single-card discard. Destroys the card. Each copy pays $3. Purple seal creates its Tarot before Trading Card destroys the card. |
| Burnt Joker | Once per round, on the first discard action | Upgrades the level of that hand. The Hook's forced discards do not count. Debuffed cards still trigger it. |
| Mail-In Rebate | Per matching card discarded | Pays $5 per card of the round's rank. |

So Q30 is answered: Faceless, Trading Card and Burnt Joker are per action. Mail-In Rebate is per card.

### Economy

- **Credit Card** (`Q21`): allows up to $20 in debt. The floor is a Credit Card effect, not a general rule. The economy layer should read it from owned Credit Cards and use $0 when none are owned. If Credit Card is sold while in debt, you cannot buy until you are back above $0. Green Stake earns no interest, regardless of debt.
- **Interest** uses positive money only, capped at $5 per round, and this cap is raised by Seed Money. The interest rules are not in the local data yet.

### Probabilities (`Q14`)

- Oops! All 6s doubles every listed probability, including undesirable ones such as Cavendish's extinction chance. This resolves `Q14`: Gros Michel, Cavendish, Bloodstone, Space Joker, 8 Ball, Business Card and Lucky card chances are all affected.
- Space Joker is 1 in 4 and upgrades the hand before scoring. Business Card is 1 in 2 per face card scored. 8 Ball is 1 in 4 per scored 8.
- Negative editions appear on shop jokers with a 0.3% chance.
- The Soul has a 3 in 1000 chance to replace any card in an Arcana or Spectral slot. This is the only way Legendary jokers appear. Shop-chance tables for the rest are not on the pages fetched.

### Legendary jokers (`Q22`)

Legendary jokers are only obtained from The Soul. They cannot be bought from the shop. Their code buy price is 20, but local data uses null, which is correct for "not a shop item". They never naturally have Eternal, and are coded to accept Perishable and Rental but cannot receive them.

### Negative edition and slots (§13)

- The Negative edition still works when the joker is debuffed. Only selling reduces the slot count. Local data and §13 agree that Negative takes no slot and adds one.
- Negative jokers can be bought even when all slots are full.
- Invisible Joker and Ankh remove Negative from their copy. This is the only way to remove an edition in the game.
- Known bug: a debuffed joker that gains Negative afterwards (Crimson Heart, or a Perishable joker) does not increase the slot count, but selling it still reduces the slot count. The wiki calls this likely a bug. Do not copy this into the engine as intended behaviour without a decision.

### Blinds and antes

- **The Ox** (`Q3`, §5): sets money to $0 when the most played hand is played. Ties are broken at random. The most played hand is fixed when entering the ante, so changing it during the Small or Big Blind does not change the target. Royal Flush is a Straight Flush. Only the scoring hand's type counts, not hands contained in it.
- **Chicot** and **Luchador** disable boss effects. The Wall and Violet Vessel return to 2x. The Needle does not get its score increase.
- **Showdown blinds** can be rerolled and disabled like normal bosses. Rerolls on Ante 8, 16, 24, and 32 always give a showdown blind. Rerolls on other antes give a normal boss.
- **Purple and higher** (Orange, Gold) use the Purple column of `antes.yaml`. Blue and below Purple use the Green column from Green up. Purple does not add the Green column on top. This resolves §5 Q1: a Purple run reads the Purple column only.
- **Mr. Bones** saves a blind if you score at least 25% of the target. The reward is not paid.

### Hand hierarchy (§6 Q2)

A higher-ranked hand type always wins over a lower one, regardless of level or score. Example: 9 9 9 9 2 all of one suit is Four of a Kind, never a Flush. This resolves the question as "highest-ranked type", as `hands.yaml`'s order already assumes.

### Secret hands

Flush Five, Flush House and Five of a Kind are secret. Their Planets (Eris, Ceres, Planet X) are only available in the run after the hand is played. This matches §13 and `planets.yaml`.

## 3. Design decisions this review changes or confirms

| Item | Decision | Source |
|---|---|---|
| Per-card joker timing | Interleaved, per card. Confirmed. | §10, activation guide |
| Retriggers repeat per-card joker effects | Yes. Confirmed. | activation guide, Mime, Hack pages |
| Copyable list | The 29-joker list is correct. Confirmed. | per-joker infoboxes |
| Madness self-destruct | Cannot destroy itself. | Madness page |
| Ceremonial Dagger | Destroys right joker at blind selection, gains 2x its sell value. | Dagger page |
| Riff-Raff with no room | Creates nothing, with the listed exceptions. | Riff-Raff page |
| Green Joker floor | 0. Confirmed. | Green Joker page |
| Ramen floor | X1, not 0. Self-destructs at 100 discards. | Ramen page (see D2) |
| Ride the Bus with Pareidolia | Resets every hand. | Pareidolia and Ride the Bus pages |
| Hiker bonus | Separate permanent field on the card. | Hiker page |
| Discard hooks (Q30) | Faceless, Trading Card, Burnt: per action. Mail-In Rebate: per card. | joker pages |
| Credit Card floor | Owned Credit Card sets it. | Credit Card page |
| Legendary jokers | Only from The Soul. Not in shop. | Legendary Jokers page |
| Hand hierarchy | Highest type wins. | Poker hands page |
| Purple stake antes | Purple column only. | Blinds and Antes page |

## 4. Discrepancies and their status (applied 2026-12-03)

All six are applied in `design.md` and the data comments. D5 is not a data change: it is recorded as an open question.

- **D1 (important, applied): stage order in §12.** Move independent jokers after held-in-hand cards. Add the on-played stage before scoring, and the Observatory and Plasma steps at the end. Within a played card, put the seal before the edition. Affects Steel versus Joker mult.
- **D2: Ramen.** The design's default (floor at 0) is wrong. Set the floor to X1 and add the 100-discard self-destruct. Ramen is in `jokers.yaml` as xmult, which is right.
- **D3: Brainstorm timing.** Resolved 2026-12-05: Brainstorm copies the current leftmost joker; moves are allowed between hands, not during scoring.
- **D4: Stake deck unlock wording** in `stakes.yaml`. Change to "win on this stake or harder with any deck".
- **D5: Ante rounding past 8.** The wiki formula is "rounded to two significant digits", but `antes.yaml` matches truncation (for example, 115,400 is stored as 110,000, and 7.28e6 as 7.2e6). Either the wiki's own table or the game truncates. Confirm against the in-game Collection values before changing the data. Do not change it on the formula alone.
- **D6: rules.yaml.** Hand size 8, 3 discards, $4, and 2 consumable slots still need a source. Mark them "verified" only after that check.

## 5. Still open

- **Splash and Hanging Chad or Hack:** the Splash page says extra cards trigger seals, enhancements and joker effects. It does not say whether Hanging Chad or Hack treat those extra cards as the first or retriggerable scoring cards. Inferred as yes; confirm.
- **Riff-Raff creating Cavendish:** needs a per-run flag recording that Gros Michel was destroyed. The data has no such flag yet.
- **Madness copied by Blueprint:** whether the copy destroys a random joker. The wiki says Blueprint does not copy "card destruction (ex. Trading Card)" but does not mention jokers destroyed by Madness.
- **Purple seal count (mechanism Q20):** one Tarot or two for two Purple-sealed cards discarded at once. Not covered by the pages fetched.
- **Midas Mask permanence:** not stated on the page (checked 2026-12-03). The effect is "All played face cards become Gold cards when scored," with no mention of whether the change persists.
- **Certificate, Ancient Joker, Castle, The Idol and Mail-In Rebate RNG streams:** the wiki does not name streams. These stay design choices.
- **Chance tables** for booster packs, shop rarities and vouchers (`Q25` to `Q27`): not in the pages fetched. The Shop page and Booster Packs page need a second pass.
- **Chicot and Campfire:** the wiki says Campfire resets on a Boss Blind defeat and does not mention Chicot (checked). Kept as the default.
- **Purple Seal with several sealed cards in one discard:** not stated (checked). One Tarot per sealed card, if a slot is free, is confirmed.
- **Brainstorm timing (superseded):** the earlier round-end rule was withdrawn on 2026-12-05. The copy follows the current order; see §10.
- **Default hand size, starting money, discards, consumable slots:** resolved 2026-12-03 from the dedicated pages, not the deck pages: hand size 8 (Hand size page), 3 discards (Discards page; Blue and above take 2), $4 (Money page), 2 consumable slots (Consumable slot page). Also confirmed: 4 hands (Hands page), 5 joker slots (Joker slot page). `rules.yaml` is updated to match.
- **Round payouts for unused hands:** not in the data. The Hands page says unused hands pay $1 each on the Cash Out screen, $2 each in Green, and nothing under The Omelette or Mad World. Add to the economy design.
- **Interest:** $1 per $5 held, capped at $5 per round (no interest above $25). Seed Money and Money Tree raise the cap to $10 and $20 (Interest page). To the Moon adds $1 per $5. Golden Joker and Rocket pay after the round is over, so they do not count toward interest that round.
- **The Idol and Castle:** resolved. The Idol uses a random non-Stone card from the deck, changed each round. Castle picks a suit in proportion to the deck's suit composition, changed each round.
- **Negative bug case:** how the engine should model the debuffed-then-Negative case. Default: follow the wiki, since it is a known quirk, but this needs a decision.

## 6. Connections to check when implementing

- Splash, Hanging Chad and Hack: Splash makes every played card score, so under Hanging Chad the "first scoring card" may be the first played card. Whether Hack retriggers extra Splash cards is inferred, not stated (see Still open).
- Pareidolia and Ride the Bus, Obelisk: Pareidolia makes face checks true for jokers too, so it also affects Sock and Buskin retriggers and Business Card.
- Madness and Ceremonial Dagger and Riff-Raff: a destroyed joker can free a slot for Riff-Raff, and a destroyed Negative joker has the Negative exception above.
- Blueprint and Invisible Joker: a copy keeps scaling, edition and stickers only where the wiki says so. Blueprint does not copy edition effects; Invisible Joker copies the scaled value.
- Chicot and every boss rule: disabling a boss also turns off The Wall's and Violet Vessel's extra score, but not The Needle's removal of its score increase.
- Vouchers and stakes: Typecast and Challenge decks are out of scope, so do not model their effects yet.

## 7. Tarots, spectrals and bosses (checked 2026-12-04)

Wiki pages read for the M1 and M2 implementation. The rules are summarised here; the code is in `consumables.py` and `bosses.py`.

**Tarots.** The Fool creates the last Tarot or Planet used, never itself. Magician, Empress and Hierophant enhance 2 selected cards (Lucky, Mult, Bonus). Lovers, Chariot, Justice, Devil and Tower enhance 1 (Wild, Steel, Glass, Gold, Stone). High Priestess creates up to 2 Planets and Emperor up to 2 Tarots, if there is room. Hermit doubles money up to $20. Wheel of Fortune adds an edition to a random Joker with a 1 in 4 chance. Strength raises up to 2 cards by one rank, and an Ace becomes a 2. Hanged Man destroys up to 2 cards, permanently. Death turns the left card into a copy of the right one. Temperance pays the total sell value of the Jokers, up to $50. Star, Moon, Sun and World convert up to 3 cards to Diamonds, Clubs, Hearts and Spades. Judgement creates a random Joker, if there is room.

**Spectrals.** Familiar, Grim and Incantation destroy one random hand card and add 3 face, 2 Ace or 4 numbered enhanced cards. Talisman adds a Gold Seal; Aura adds Foil, Holographic or Polychrome to one card; Deja Vu, Trance and Medium add Red, Blue and Purple Seals. Sigil makes the hand one random suit; Ouija makes it one random rank and costs 1 hand size. Immolate destroys 5 random cards and pays $20. Cryptid creates 2 copies of one card, which keep enhancement, edition and seal. Black Hole levels every hand up one. Wraith, Ectoplasm, Ankh, Hex and The Soul need Jokers. Ankh and Hex destroy the other Jokers, never Eternal ones.

**Silent on the wiki (engine decisions):** whether 0 cards is allowed for "up to N"; Stone, face and debuffed cards for most tarots; how many cards Familiar and Immolate need; what happens to creation when the slots are full (the engine frees the used item's slot first).

**Bosses.** The Hook discards 2 random cards per hand played; the wiki does not give the order against the refill. The Ox: the most played hand, counted over the run, is fixed when the ante starts; ties are random. Face-down cards (House, Wheel, Mark, Fish) are hidden; the wiki does not say they are debuffed. The Serpent draws 3 cards after a play or discard and can exceed the hand size (no minimum or cap is stated). The Pillar debuffs cards played earlier in the same ante. The Flint halves base chips and mult, rounded up. The Eye forbids a hand type already played this blind; the Mouth allows only the first type. Breaking either sets chips and mult to 0 and wastes the hand. The Psychic requires exactly 5 cards. The Needle sets hands to 1; The Water sets discards to 0. Amber Acorn flips and shuffles the Jokers once, at the start of the blind. Crimson Heart disables one random Joker per hand and never repeats the same one twice in a row unless it is the only Joker. Verdant Leaf debuffs all cards until a Joker is sold; Cerulean Bell forces one selected card. Both are not implemented.

