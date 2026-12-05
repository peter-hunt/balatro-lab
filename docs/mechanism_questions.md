# Mechanism rulings and divergences

**The wiki ([balatrowiki.org](https://balatrowiki.org), pages at `https://balatrowiki.org/w/<Page>`) is the source of truth for how Balatro works.** This file does not copy wiki rules. It records only three things the wiki cannot tell you:

1. **Divergences:** places where the engine does something the wiki contradicts or where the code is incomplete, so someone can fix them.
2. **Rulings:** what the engine does where the wiki is silent or ambiguous, and why.
3. **Deferred:** decisions waiting on data or a later design pass.

Why it is built this way: an earlier version of this file restated wiki rules and tracked "checked" status for about 100 items. Several entries went stale within a day (Castle, Matador, Hieroglyph and Trading Card had all changed in code or been misread), and some numbers were used twice. Restated wiki text and copied statuses drift, so they were removed. Before you change or rely on a mechanic, read its wiki page. Each entry below names the page. Where an entry says "wiki silent", that is a claim about the page as read on 2026-12-05; re-read it before treating it as settled.

Settled rulings (the owner's decisions, and the engine rules that the wiki settled) live in [design.md](design.md) section 13. Per-feature detail is in [shop.md](shop.md), [tags.md](tags.md) and [boss_blinds.md](boss_blinds.md).

**Entry ids.** `Q` and `R` ids are the historical question numbers, kept so older code comments and docs still resolve. The old file used 31 to 35 three times, so those entries now have prefixes: `T31` to `T35` for tags, `M4-31` to `M4-42` for the joker pass. Code that cites a bare `Q` number means the entry here with that number.

## 1. Divergences: the engine differs from the wiki

Fix these when convenient. "Page" is the wiki page to read first.

| Id | Engine now | What the wiki says | Page |
|---|---|---|---|
| D1 | **Blue Seal does nothing.** `seals.yaml` lists it, but no code creates the Planet card. | Creates the Planet card for the round's last played poker hand if the card is held in hand (room needed). | Blue_Seal |
| D2 | Erosion counts below 52 cards for every deck. | The starting size depends on the deck (52 in general, fewer for Abandoned and others). | Erosion |
| D3 | To Do List picks its hand uniformly from all 12 hand types. | Picks like a Planet card does: secret hands only once played this run. | To_Do_List |
| D4 | The Pillar tracks played cards by their full value, so adding an edition or seal later removes the debuff. | Only an enhancement change makes a card "different"; suit, rank, edition and seal changes do not. | The_Pillar |
| D5 | Death does not copy the source card's debuff (R9). A debuff is derived again on the next draw. | A card converted from a debuffed card is debuffed too. The Pillar page says the same in both directions. | Death, The_Pillar |
| D6 | Gift Card raises only jokers' sell values (Q45). Consumables have no sell bonus. | Jokers and consumables. | Gift_Card |
| D7 | Hieroglyph stops at ante 1 (Q36). | Ante 0 can be reached from ante 1. Needs ante 0 blind targets that `antes.yaml` lacks. | Hieroglyph |
| D8 | Matador pays for any played debuffed card, scoring or not (Q41). | Triggers only if the debuffed card is played and scores. A debuffed card that does not score (for example a kicker in a High Card) does not trigger it. | Matador |
| D9 | Pack pools draw uniformly (Q26, Q28, Q30). The Soul and Black Hole show far more often than the wiki's rates. | The Soul and Black Hole each have a 0.3% chance to replace a card. Black Hole replaces a Planet or Spectral card, and it can appear in Arcana packs under Omen Globe. | Black_Hole, The_Soul |
| D10 | A Blueprint or Brainstorm copy of Diet Cola does not create a tag. | Diet Cola is copyable. Selling a Blueprint or Brainstorm that copies it also creates a Double Tag. | Diet_Cola |
| D11 | Glass Card breaking is wired into scoring only. Random-destroy spectrals (Familiar, Grim, Incantation) and Glass breaks do not feed Canio. | Canio's page lists Familiar, Grim and Incantation as ways to scale it. Whether Glass breaks count is not stated there; re-read Glass_Card. | Canio |
| D12 | Marble Joker's Stone cards are debuffed under Verdant Leaf (Q61). | Not debuffed. | Verdant_Leaf |

Checked against raw wiki text on 2026-12-05 and **no longer divergent**: Castle (weighted draw by suit composition is in `engine._castle_suit`), Seltzer (removed after the 10th hand), The Serpent (the hand may grow past its size), Trading Card with The Hook (fixed 2026-12-05, see M4-31), Hieroglyph's boss (unchanged on purchase).

## 2. Rulings where the wiki is silent

Confirm in game where it matters. Rulings the owner made are marked **owner**.

### Boss blinds and consumables

- **R1. Hand-target Tarots in the shop.** The engine offers none, since the shop has no hand. (Tarot_Card is silent.)
- **R3. The Flint.** Halves the played hand's level-adjusted base chips and mult, rounded up. The wiki gives only a level-1 example.
- **R4. Face-down cards.** Score normally. (The_Mark, The_Fish and others are silent.)
- **R5. Void plays and The Eye or The Mouth.** A forbidden play scores nothing, uses the hand, and still counts its type toward the restriction.
- **R6. The Hook's order.** Discards two random cards before the refill. The wiki gives no order. Its discards count as discards for jokers (Ramen, Burnt Joker, Trading Card, Purple Seals) but do not use `discards_left`.
- **R7. The Pillar with copies.** Identical copies share a debuff (they have the same value). See D4 for the editions gap.
- **R8. "Up to N" Tarots with no card selected.** The Hanged Man and similar need at least one selected card.
- **R10. Creating from a full slot.** The used consumable's own slot is freed first, so The Emperor and The High Priestess work from a full tray.
- **Q20. Purple Seal, several cards in one discard. Owner ruling: each sealed card gives its own Tarot,** while a consumable slot is free. The Purple Seal page names no limit, and the owner decided that one Tarot per sealed card is the natural reading. Implemented in `consumables.purple_seal_tarots`, for player discards and The Hook's. If slots run out, the remaining sealed cards give nothing.
- **Q28 and Q60 to Q65.** See section 3.

### Shop, packs and vouchers

- **Q30. Chances inside packs and Standard pack cards.** Uniform in packs. Standard cards use 40% enhancement, 20% seal, 20% edition (`shop.yaml`, from a fan guide, unverified).
- **Q31. Tarot and Planet Merchant weights.** The Shop page gives 9.6 and 32 but calls them "2X" and "4X", which does not match the base weight of 4. The code uses 9.6 and 32.
- **Q32. Overstock Plus restock.** After a bought random card, every empty random card slot is refilled. Packs and the voucher are not.
- **Q33. Illusion seals.** The wiki says seals are bugged in 1.0.1o and do not appear. Nothing is drawn.
- **Q34. Upgraded vouchers.** Fresh profile: never offered, and buying one is refused, because unlock progress is not tracked. This also covers Petroglyph, Liquidation and Illusion (Q65).
- **Q35. Telescope with no hand played.** Forces no planet. Ties go to the higher hand in `HandType` order (the wiki settles the tie).
- **Q36. Hieroglyph.** Lowers the ante by 1, not below 1 (D7). The boss does not change. Hands per round never go below 1.
- **Q37. Observatory stacking.** Each held planet gives its own X1.5, applied at scoring stage 6.
- **Q38. Omen Globe and Telescope in packs.** Omen Globe rolls each Arcana card as Spectral at 20%. Telescope puts the most played hand's planet first in a Celestial pack.
- **Q39. Anaglyph's Double Tag.** Gained when a Boss Blind is won, before the final-ante win check.
- **Q63. Magic Trick weight.** Base Tarot weight (4). Whether the merchant vouchers raise it is open.
- **Q64. Liquidation's sell values.** Half the discounted price, rounded down, minimum $1.

### Tags (see [tags.md](tags.md))

- **T31. Top-up Tag** applies on gain.
- **T32. Voucher Tag** adds a voucher to the next shop at $0.
- **T33. Pack tags** add a free pack offer to the next shop, since packs open only in the shop phase.
- **T34. Orbital Tag** picks uniformly over all 12 hand types, including unplayed secret hands.
- **T35. Edition joker tags** are held until a shop has a base-edition joker. Rerolled jokers do not count.

### Jokers

- **Q40. Matador on void plays.** Pays $8 per copy on a void play (settled by the wiki and implemented in `_void_money`). Other joker money is zero on a void play.
- **Q41. Matador's trigger list.** Only blinds marked `matador_compatible` in `blinds.yaml` trigger it. The Arm needs the hand at level 2 or higher. Verdant Leaf triggers until a joker is sold. See D8.
- **Q42. To the Moon.** Each live copy adds one more capped step of base interest. Whether Seed Money's raised cap applies to the extra is not stated.
- **Q43. Mail-In Rebate and To Do List.** Drawn at round start only when owned, on the `mail_rank` and `to_do_list` streams keyed by ante and blind (the wiki names no stream). Mail-In Rebate weights ranks by the run's deck. See D3.
- **Q45. Gift Card.** See D6.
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
- **Q59. Credit Card, Showman, Oops! All 6s.** Passive flags on `PassiveMods`. The engine does not yet apply Credit Card's -$20 floor or Showman's duplicate rule everywhere in the shop. Showman's meaning of "possession" is not defined on its page.
- **M4-31. The Hook and on-discard jokers.** Hook discards run `on_discard` once. **Updated 2026-12-05:** Trading Card now triggers on every Hook discard of exactly one card, as its page says. The earlier rule (Trading Card ignores forced discards) was a misreading and is removed.
- **M4-32. Scaling gains** apply after the hand: a scaling joker scores with its counter as it stood before the hand.
- **M4-33. Sixth Sense** resolves after the hand scores (the wiki agrees).
- **M4-34 and M4-35. Stand-in picks.** Sixth Sense, Seance and Riff-Raff draw from fixed pools on the group seed. Madness destroys, and Invisible Joker duplicates, the first eligible joker in slot order, as a stand-in for the random pick.
- **M4-36 to M4-42.** Obelisk, Ramen, Blueprint copies, Erosion (see D2), Mr. Bones and Invisible Joker's copy: engine decisions recorded in the docstrings of `joker_state.py`. Mr. Bones saves a lost round at 25% or more of the target and then destroys itself.
- **Q44. Seltzer.** Removed in `on_hand_resolved`, right after the 10th hand. (An earlier note that it waited for round end is obsolete.)
- **Q62. Cerulean Bell** draws its forced card from the `cerulean_bell` stream.
- **Q-pick streams.** Consumable and joker random picks use named streams (`wheel_hit`, `judgement_rarity`, `wraith_joker`, `soul_joker`, `ankh_copy`, `hex_recipient`, `ectoplasm_joker`, ...). Their names are the engine's choice; the wiki names none. Look them up in `consumables.py`.

## 3. Deferred: needs data or a later design pass

- **Q8. Challenge decks** (Typecast and others) are out of scope.
- **Q13. Perkeo's copy** has only the Negative edition. Consumables carry no edition in the engine, so the copy is a plain id and ignores slot room.
- **Q16. Lucky Card streams.** Each roll is separate, one stream per roll, keyed by ante and round.
- **Q26, Q28, Q30. Pack pool odds.** See D9.
- **Q29. Stake sticker unlocks.** The wiki says earning a stake's sticker also unlocks every lower one, so "that stake or harder" is the rule. Profile tracking is not built, so upgraded vouchers, sticker unlocks and deck unlocks stay off (Q34).
- **Q60. Verdant Leaf and destruction.** Only a sale lifts the debuff; destroying a joker does not (the wiki says "sold").
- **Q61. Verdant Leaf and Marble Joker.** See D12.
- **Q65. Illusion and Petroglyph unlocks** are not tracked, so they cannot be bought in a fresh profile. Tests set the voucher directly.
- **Luchador and Chicot stacking.** Disabling is one boolean, so extra copies add nothing.
- **Glass Card held or discarded.** The page ties breaking to scoring. The engine breaks only scored Glass cards.
- **Riff-Raff and Wraith details.** Riff-Raff draws uniformly among Common jokers and may duplicate owned ones. Wraith falls back to Common when every Rare is owned.
