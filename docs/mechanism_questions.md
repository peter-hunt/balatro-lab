# Mechanism questions

Open questions for the mechanics. Answered rules are recorded in [design.md](design.md) (section 13). Question numbers are kept stable so older references still resolve; answered items are removed from this list.

## Open

None of the questions below are blocking, but these still need an answer.

20. Purple seal, several cards in one discard: the wiki says one Tarot per sealed card discarded, if a consumable slot is free. It does not say what happens when two or more sealed cards are discarded in one action. Confirm when the Tarot logic is designed.


## Deferred: needs data or a later design pass

8. Typecast is a challenge deck, so it is out of scope for now. Challenge decks are a separate topic, recorded for later.
13. Perkeo copies consumables, and the copy has no modifiers other than the Negative edition it creates. Booster pack modifiers and their chances were also raised here. Revisit with the RNG and chances work.
16. Lucky's two rolls are separate chances, each with its own RNG stream. Keying the stream by ante and round is the likely default, to be designed with the RNG work.
26. Booster Pack contents: which items can appear in each pack kind, and the chance of each. Answered in part: kinds, sizes, prices, picks and offer weights are in `data/packs.yaml` (wiki, 2026-12-03). Still open: the chances inside each pool. The code draws uniformly for now (tarots, spectrals, unlocked planets, and jokers by rarity), see `packs.py` and [shop.md](shop.md) section 9.
28. Consumable chances, including Black Hole and The Soul. Not yet provided. The consumable lists are coming next. The lists are in `data/tarots.yaml` and `data/spectrals.yaml`; the chances are still open. The spectral chances are reduced for The Soul and Black Hole in the Arcana and Celestial packs.
29. Stake-based sticker unlocks (black, orange, gold). Stake data comes later.

## Open from the M1 and M2 rules pass (2026-12-05)

Engine decisions where the wiki is silent or unclear. Check in game where it matters (R1 and R2 most of all).

- **R1. Hand-card tarots and spectrals in the shop.** The engine offers no targeted pick while the shop is open, since the shop has no hand. Does the game let you pick cards from your deck or hand there?
- **R2. The Serpent.** The wiki says "always draw 3 cards". The engine draws the larger of 3 and the normal refill, so the hand never drops below its size because of the boss. Does the hand grow past its size?
- **R3. The Flint.** The engine halves the current chips and mult at every level. The wiki gives level-1 examples only. Is it only the base values?
- **R4. Face-down cards.** The engine scores them normally. Confirm in game.
- **R5. Void plays and the Eye and Mouth.** A void play still counts its hand type for The Eye and The Mouth. Does the wiki's penalty count it?
- **R6. The Hook.** The engine discards before the refill, and the discards do not use a discard. The wiki does not state the order.
- **R7. The Pillar with identical cards.** Cards are tracked by value, so a copy of a played card is also debuffed. The wiki does not address duplicates.
- **R8. "Up to N" and Hanged Man with no cards.** The engine requires at least one card for "up to N" tarots. The wiki is silent on zero.
- **R9. Death and debuffs.** The wiki says a converted card takes the debuff of its source. The engine does not copy debuffs; they are set again on the next draw.
- **R10. Creation from a full slot.** The engine frees the used item's own slot first, so The Emperor and The High Priestess can be used from a full slot. Confirm.

## Open from the M6 tags pass (2026-12-05)

Engine decisions for tags where the repo docs and the wiki do not settle the timing. See [tags.md](tags.md) for the rules as built.

- **31. Top-up Tag timing.** Built as immediate on gain (two Common Jokers if there is room). The roadmap line said "free item in the next shop". Confirm in game.
- **32. Voucher Tag price.** Built as one extra voucher in the next shop, at $0. The wiki does not say whether it is free. Confirm in game.
- **33. Pack tags.** Built as a free pack offered in the next shop, because packs open only in SHOP. In game the pack may open at once on skip. Confirm.
- **34. Orbital Tag hand.** Built as uniform over all 12 hand types, including ones not yet unlocked by a played hand. The wiki does not say whether gated hands are excluded.
- **35. Edition joker tags.** Built as the first base-edition joker in the shop, and held until a shop has one. Rerolled jokers are not counted. Confirm whether a reroll can carry the tag.

## Open from the M5 shop and pack pass (2026-12-05)

- **Q30. Chances inside packs, and Standard pack card odds.** Pack pool chances stay uniform; the wiki gives none. Standard pack cards use 40% enhancement, 20% seal and 20% edition (`shop.yaml`, unverified: fan guide and the Shop page's Illusion figure). Check in game.
- **Q31. Tarot and Planet Merchant weights.** The Shop page gives weights 9.6 and 32 but calls them "2X" and "4X", which does not match the weights against 4. The code uses 9.6 and 32. Check the frequency in game.
- **Q32. Overstock Plus restock.** Read as: after any bought random card (joker, tarot, planet, spectral), every empty random card slot is refilled. Packs and the voucher are not refilled. Confirm the exact wording in game.
- **Q33. Illusion seals.** The wiki says seals are bugged in 1.0.1o and do not appear in the shop. The intended behaviour is not decided, so nothing is drawn.
- **Q34. Upgraded vouchers.** Kept as a fresh profile: the shop never offers an upgraded voucher, and buying one directly is refused. No profile store exists to track unlock progress.

## Open from the M7 vouchers and decks pass (2026-12-05)

Choices made where the repo and wiki are silent. Check in game where it matters.

- **Q35. Telescope with no hand played.** No planet is forced, since the most played hand is undefined. Ties between most played hands go to the higher hand in the hierarchy (the order of `HandType`). Confirm the tie rule in game.
- **Q36. Hieroglyph and the ante.** Buying it lowers the ante by 1, not below 1, and the boss of the lowered ante is drawn again (the old boss's count is undone). At ante 1 only the hand is removed. Hands per round do not go below 1. Confirm that the ante and boss change in game.
- **Q37. Observatory stacking.** Each planet card held in the consumable area gives its own X1.5 on the played hand, so two Mercury cards give X2.25. It applies at scoring stage 6, after the independent jokers and before Plasma. Confirm the stacking.
- **Q38. Omen Globe and Telescope in packs.** Omen Globe rolls each Arcana card as Spectral with 20%. Telescope replaces the first choice of a Celestial pack with the most played hand's planet, unless it is already there.
- **Q39. Anaglyph's Double Tag timing.** The Double Tag is gained when a Boss Blind is won, before the final-ante win check, so it is held even after the last boss.
- **Q40. Matador on a void play.** Void plays score nothing, so the engine pays no joker money on them, including Matador's $8 when the void was the trigger (The Psychic, The Eye, The Mouth). Confirm whether Matador still pays.
- **Q41. Matador's trigger list.** Only blinds marked `matador_compatible` in `blinds.yaml` can trigger it. The Arm and The Flint count on every hand. The Ox counts on its fixed hand. The debuffing blinds count when a played card is debuffed. The Psychic, Eye and Mouth count on a void play. Verdant Leaf is not implemented, so it never triggers. Confirm each in game.
- **Q42. To the Moon's extra interest.** Each live copy adds one more step of the base interest, so the extra uses the same capped steps (`min(cap, money // 5)`). Debuffed copies add nothing. Confirm whether Seed Money's raised cap applies to the extra.
- **Q43. Round-chosen rank and hand (Mail-In Rebate, To Do List).** Drawn at round start only when the joker is owned, so other runs draw nothing extra. Mail-In Rebate picks a rank weighted by the run's deck (Ace if the deck has none). To Do List picks uniformly from all hand types. The streams are `mail_rank` and `to_do_list`, keyed by ante and blind; the wiki names neither stream.
- **Q44. Seltzer leaves at round end.** It is removed at the first round end after its 10th hand, not at once, since no joker hook runs after a played hand. It holds its slot until then but does nothing once spent.
- **Q45. Gift Card and consumables.** Consumables have no sell bonus in the engine, so Gift Card changes only the jokers' sell bonuses.
- **Q46. Trading Card's destruction.** The destroyed card leaves the run's deck and the round's discard pile (the first matching card). Two Trading Cards destroy one card, not two.
- **Q47. Burnt Joker's hand.** The hand is the poker hand the discarded cards make, evaluated with the default rules (Four Fingers and Smeared Joker do not apply here). Debuffed cards count.
- **Q48. Cloud 9 and Stone cards.** Cloud 9 counts 9s that are not Stone cards. Hack and Sock and Buskin ignore Stone cards for rank; Sock and Buskin uses the face-card check, so Pareidolia counts.
- **Q49. Business Card is not implemented.** Its effect is only its 1 in 2 chance, so it waits for the chance helper in `joker_chance.py`.
- **Q50. Delayed Gratification counts unused discards.** It pays $2 for each discard left at round end, only if no discard action was taken this round. The Hook's forced discards are not discard actions.
- **Q51. Joker rolls (chance pass, 2026-12-05).** One seed is drawn from the `effect/ante=N` stream per group of hooks (a played hand, a blind selected, a round end, a discard, an opened pack, a sold card). Each chance inside the group is keyed by the joker's slot, its id, the card position and repeat, and the event. A retrigger of a card rolls again. A copy rolls with its own slot. Confirm in game that retriggers of 8 Ball and Bloodstone each roll.
- **Q52. Hiker's bonus starts on the next scoring.** The +5 is kept on the card in the run's deck and counts from its next scoring, not the hand that gave it. Retriggers of the card each add +5.
- **Q53. Midas Mask converts on its own scoring.** It runs after the card's own enhancement for that hand, so a Mult or Bonus card keeps its effect for the hand that converts it. The Gold change is permanent in the run's deck.
- **Q54. Space Joker's level-up comes before scoring.** The chance is read before the hand scores, and the hand scores at its new level. The level stays for the run.
- **Q55. DNA's copy goes on top of the draw pile.** The copy is drawn by the refill after the play, so it is in hand for the next play. Cards added by jokers go on top of the draw pile, not the bottom.
- **Q56. Certificate's card is in hand and the deck, not the draw pile.** It is added to the hand at round start and to the run's deck, and it is not shuffled into the round's draw pile.
- **Q57. Random Tarots from jokers.** 8 Ball and Hallucination create a Tarot drawn uniformly from the Tarot pool (`consumables.create_random_tarot`), only when a consumable slot is free.
- **Q58. Ancient Joker and The Idol pick at blind select, then at each round end.** A joker that is owned from the start picks its first suit or card at the first blind. The Idol draws its card from the run's deck, not Stone cards. A copy reads its source's pick and never picks.
- **Q59. Credit Card, Showman and Oops! All 6s are passive flags.** `PassiveMods.credit_card`, `showman` and `odds_doubled` are read from owned jokers. The shop and economy must read them; the engine does not yet apply the -$20 floor or the duplicate rule.


## Decisions from M4 families 7 to 9 (2026-12-05)

Engine decisions where the wiki is silent, taken to build the scaling, copying and destruction jokers. Check in game where it matters.

31. **Hook discards count as discards for jokers.** The Hook's two discards now run `on_discard` once (one discard action). This also reaches Faceless Joker, Burnt Joker, Trading Card and Hit the Road. Confirm in game.
32. **Scaling gains apply after the hand.** A scaling joker scores with its counter as it stood before the hand, and the gain is stored after scoring. Its destruction or creation runs in `on_hand_resolved`, after the hand's state changes.
33. **Sixth Sense resolves after the hand scores.** The single 6 still scores, then is destroyed and a Spectral is created. The wiki says it destroys the card on play; confirm whether it scores.
34. **Random picks without the RNG.** Tarots draw from the run's stream (`RANDOM_TAROT`). Spectrals (Sixth Sense, Seance) and common jokers (Riff-Raff) rotate through a fixed pool, starting at the joker's own counter. The lead should wire real draws for these.
35. **Madness and Invisible Joker picks.** Madness destroys the first eligible joker in slot order. Invisible Joker duplicates the first owned joker in slot order. Both are stand-ins for the random pick.
36. **Obelisk.** A hand tied for most played counts as the most played hand. The first hand of a run is not the most played, so it gains.
37. **Ramen.** Its counter holds the total cards discarded in the run, and it self-destructs at 100. Its value is X2 minus 0.01 per card, floored at X1.
38. **Copies.** A Blueprint copy of Madness still destroys a joker (the destruction is not a state change). A Blueprint copy of Ceremonial Dagger does nothing, since the copy does not know its slot.
39. **Castle's suit.** The suit is the one the deck has most of, not a random suit each round. Stand-in for the round draw.
40. **Erosion.** The starting deck size is 52, the standard deck. Decks that start smaller will read differently.
41. **Mr. Bones.** A lost round with at least 25% of the target chips is won (chips set to the target), and Mr. Bones self-destructs. An Eternal Mr. Bones saves the round and stays.
42. **Invisible Joker's duplicate.** The copy keeps the source's counter (a copy of an Invisible Joker starts at 0), stickers and sell bonus. Negative is removed from the copy.

## Wiki audit 2026-12-06 (agent E)

Checked on balatrowiki.org (pages at `https://balatrowiki.org/w/<Page>`, fetched 2026-12-05 to 06). Status: **settled** = the wiki answers it; **open** = wiki silent or unclear (what would settle it is in the rule column); **contradicts** = the wiki says something different from the engine or from design.md section 13. Not checked: entries marked "not checked".

| ID | Wiki rule or answer | URL | Status |
|---|---|---|---|
| 20 | One Tarot per sealed card discarded, if a slot is free. Count for several sealed cards in one discard not stated. | Purple_Seal | open |
| R1 | Tarot page does not say whether hand-target tarots can be used in the shop. | Tarot_Card | open |
| R2 | Serpent: "always draw 3 cards" after a play or discard. Hand growth not stated. | The_Serpent | open (growth) |
| R3 | Flint: "halves the Base Chips and Mult for the poker hands that were played in this round", rounded up. Only a level-1 example. Engine halves current values, which the wiki wording does not say. | The_Flint | open (leans against engine) |
| R4 | Not checked. | | open |
| R5 | Eye, Mouth: a forbidden play scores nothing and forces Chips and Mult to 0, "wasting the hand". Whether it counts toward the restriction is not stated. | The_Eye, The_Mouth | open |
| R6 | Hook: discards two cards after each played hand. Order versus draw not stated. Hook discards do not prevent Delayed Gratification. | The_Hook | open |
| R7 | Pillar: debuffs cards "previously played in the current Ante". Duplicates not stated. | The_Pillar | open |
| R8 | Hanged Man: "Destroys up to 2 selected cards". Zero selected not stated. | Hanged_Man | open |
| R9 | Death: "If Death is used on a debuffed card, the converted card will be debuffed as well." Copies "All properties, such as Enhancements, Editions". | Death | contradicts (engine does not copy debuffs) |
| R10 | Emperor: "Creates up to 2 random Tarot cards (Must have room)". Freeing the used slot first not stated. | The_Emperor | open |
| R-Psychic | Psychic: non-five-card play scores nothing. Legality and whether it uses a hand not stated. | The_Psychic | open |
| 31 | Top-up Tag: "Create up to 2 Common Jokers (Must have room)". Timing not stated. | Tag | open |
| 32 | Voucher Tag: "Adds one Voucher to the next shop". Price not stated. | Tag | open (price) |
| 33 | Pack tags (Buffoon, Standard, Meteor, Charm) are described as free. When they open not stated. | Tag | open (timing) |
| 34 | Orbital Tag: "Upgrade [hand] by 3 levels". Exclusion of unplayed hands not stated. | Tag | open |
| 35 | Edition tags: "Next base edition shop Joker is free and becomes [edition]". Reroll behaviour not stated. | Tag | open |
| 26 | Booster pack pools: no per-item odds on the page. Packs can contain duplicate cards. | Booster_Pack | open |
| 28 | Black Hole: 0.3% chance to replace a planet or spectral card in Celestial and Spectral packs. The Soul: 3/1000 for each card in Arcana and Spectral packs. No reduction in Arcana or Celestial packs is stated. | Black_Hole, The_Soul | partly settled; reduction in engine data not on wiki |
| 29 | Stake stickers: "Used this Joker to win on Black/Orange/Gold Stake". "Or harder" not stated. | Stake_Stickers | open ("or harder") |
| 13 | Perkeo: "creates a Negative copy of any random consumable card held ... when leaving The Shop". Other modifiers not stated. | Perkeo | partly settled |
| 16 | Lucky: "Both effects are rolled separately". Stream keying is not a wiki topic. | Lucky_Card | settled (separate rolls); stream open |
| 30 | Pack item odds and Standard card odds not stated. | Booster_Pack | open |
| 31 (M5) | Shop: Tarot Merchant weight 9.6 is "2X more frequently"; Tycoon 32 is "4X". Planet weights not given. The 9.6/4 ratio still does not match 2X. | Shop | open |
| 32 (M5) | Overstock Plus: "increases the number of sold cards to 3 and 4". Restock rule not stated. | Overstock | open |
| 33 (M5) | Illusion: effect says shop cards "may have an Enhancement, Edition, and/or a Seal". 1.0.1o bug: no seals in shop. Chance not stated. | Illusion | open (rate) |
| 34 (M5) | Upgraded vouchers need the base voucher claimed first and an unlock condition met. Direct purchase not stated. | Voucher | settled (shop rule); direct buy open |
| 35 | Telescope: "In case of a tie, Telescope picks the higher-tier hand." No-hand case not stated. | Telescope | settled (tie); no-hand open |
| 36 | Hieroglyph: lowers ante by 1, costs 1 hand per round. Boss does not change after purchase; a reroll changes it. "Ante 0 can be reached by purchasing a Hieroglyph on Ante 1." | Hieroglyph | contradicts (boss redraw and not-below-1 both differ) |
| 37 | Observatory: planet cards in the consumable area give X1.5 for their hand. Stacking of several not stated. | Observatory | open |
| 38 | Omen Globe: each Tarot in an Arcana pack has a 20% chance to become Spectral. Telescope: Celestial packs "always contain the Planet card for your most played poker hand." | Omen_Globe, Telescope | settled |
| 39 | Anaglyph: "After defeating each Boss Blind, gain a Double Tag." Final-ante timing not stated. | Anaglyph_Deck | open |
| 40 | Matador triggers on "any hand that contains a debuffed card, or will not score", naming The Eye, The Mouth and The Psychic non-scoring hands. | Matador | contradicts (engine pays nothing on void plays) |
| 41 | Matador list: Arm triggers only "if the played hand's level could be decreased" (engine: every hand). Flint, Ox, Eye, Mouth, Psychic, the suit and face blinds and the Pillar match. Verdant Leaf: "if no Joker has been sold yet". Only listed blinds can trigger. | Matador | contradicts (Arm); rest settled; Verdant Leaf not implemented |
| 42 | To the Moon: "$2 interest for every $5 held with two copies, $3 with three", so each copy adds $1 per $5. Seed Money raises the cap to $10. Whether the raised cap applies to the extra is implied by the $20 example, not stated. | To_The_Moon, Seed_Money | settled (per copy); cap applicability partly open |
| 43 | Mail-In Rebate: rank chosen from the deck's composition, so common ranks more often. Fallback when no ranked cards: $5 per discarded Ace. RNG stream not named. To Do List: chooses "[Secret hands] if they have been played at least once". | Mail-In_Rebate, To_Do_List | Mail-In settled (weighting); To Do List contradicts (engine picks uniformly from all 12, including unplayed) |
| 44 | Seltzer: "Retrigger all cards played for the next 10 hands". "Removed after the 10th hand is played and retriggered" (Drank!). Round-end removal is not stated. | Seltzer | contradicts (engine holds the slot to round end) |
| 45 | Gift Card: "Add $1 of sell value to every Joker and Consumable card at end of round." | Gift_Card | contradicts (engine: jokers only) |
| 46 | Trading Card: first discard of a round with one card destroys it and pays $3. Two copies: each pays $3, only the first discard applies. | Trading_Card | settled (one card destroyed); round discard pile not stated |
| 47 | Burnt Joker: "Upgrade the level of the first discarded poker hand each round". Evaluation rules (Four Fingers, Smeared Joker) not stated. Debuffed cards count. | Burnt_Joker | open (evaluation); debuff settled |
| 48 | Cloud 9: "$1 for each 9 in the player's complete Deck". Stone cards not stated. | Cloud_9 | open (Stone) |
| 49 | Business Card: "1 in 2 chance to give $2" per scored face card, activation "On Scored". | Business_Card | settled (rule); not implemented |
| 50 | Delayed Gratification: "$2 per discard if no discards are used by end of the round". Hook's forced discards do not block it. Counting unused discards is only implied. | Delayed_Gratification | partly settled |
| 51 | Joker roll stream keying. Not a wiki topic. | | open |
| 52 | Hiker: "Every played card permanently gains +5 Chips when scored". Each later scoring adds +5. A Red Seal adds another +5 per play. Whether the hand that gives it also counts is not explicit. | Hiker | settled (retrigger); timing partly open |
| 53 | Midas Mask: "All scored face cards become Gold". Permanence implied by the Vampire note, not stated. Mult or Bonus interaction not stated. | Midas_Mask | open (partial) |
| 54 | Space Joker: "The upgrade is triggered before scoring of the hand". Persistence of the level not stated. | Space_Joker | settled (timing); persistence open |
| 55 | DNA: "the copy is drawn to hand" after scoring. Top or bottom of draw pile not stated. | DNA | open (placement) |
| 56 | Certificate: card "put directly into your hand" and "stays in the deck". Draw pile not stated. | Certificate | settled (hand and deck); draw pile open |
| 57 | 8 Ball: "1 in 4 chance ... to create a Tarot card (Must have room)". Hallucination: 1 in 2 chance. Tarot pool not stated. | 8_Ball, Hallucination | open (pool) |
| 58 | Ancient Joker: suit changes at end of round, "evenly amongst the 3 suits it is not currently using". Copies pick the same suit. The Idol: target chosen "at the end of each round" from a random non-Stone card. First pick at the first blind not stated. | Ancient_Joker, The_Idol | open (first pick) |
| 59 | Credit Card: "Go up to -$20 in debt". Oops! All 6s: "Doubles all listed probabilities", including Business Card, 8 Ball and Space Joker. Showman: duplicates for Joker, Planet, Tarot, Spectral. "Possession" not defined. | Credit_Card, Oops!_All_6s, Showman | Credit Card and Oops settled; Showman open |
| 31 (M4) | Hook discards: Delayed Gratification is not prevented, and Trading Card "can activate more than once in a Blind" because the Hook's discard does not count toward the player's discards. Burnt Joker does respond to Hook discards. | The_Hook, Delayed_Gratification, Trading_Card | contradicts (engine counts Hook discards for all jokers) |
| 33 (M4) | Sixth Sense: "activates after all scoring is completed", then destroys the 6 and creates a Spectral. | Sixth_Sense | settled (scores first) |
| 35 (M4) | Madness slot-order pick: not on wiki. Wiki says Madness "will always destroy a non-Eternal Joker", and cannot destroy itself. | Madness | open (pick order) |
| 38 (M4) | Madness is copyable, but whether a copied Madness destroys is not stated. | Madness | open |
| 39 (M4) | Castle: suit "chosen proportionally to the suit composition of the current deck", changes each round. Engine uses the most common suit. | Castle | contradicts |
| 6 (sec 9) | Copier and destroyer jokers: Madness copyable, destruction by a copy not stated. | Madness | open |
| 7, 12 (sec 9) | Joker Stencil and Campfire/Chicot: not checked. Campfire resets on Boss defeat per the wiki_review; Chicot not stated. | | open |
| 8 (Typecast) | Challenge deck, out of scope. Not checked. | | open |
| 36-42 (M4), 37 (Ramen), 40 (Erosion), 41 (Mr. Bones), 42 (Invisible Joker copy), 32, 34 | Not checked, or not a wiki topic. | | open |

Summary of this audit: contradictions with engine behaviour are R9, R3 (leans against), 36, 40, 41 (Arm), 43 (To Do List), 44, 45, 39 and M4-31. Settled or partly settled: 20-ish items across the list (see the Status column).

Contradictions with design.md section 13 (rulings are NOT changed here): see the "Checked on the wiki" subsection in design.md section 13.
- **Trading Card, once per Blind.** Section 13 (Mechanism Q30) says Trading Card fires on the first discard of a blind. Wiki (Trading_Card, The_Hook): "Hook is a noted exception: its discard does not count toward the player's discards, so Trading Card can activate more than once in a Blind."
- **Showman, "possession".** Section 13 says "currently owned". Wiki (Showman): "does not define possession", and a related note says a duplicate "will be able to appear as a duplicate again even if the Showman is sold". Not a clear contradiction; the ruling is unconfirmed.

## Decided by the lead, 2026-12-06

- **The Hook's discards reach on-discard jokers, except Trading Card.** The user said the Hook triggers these jokers, per balatrowiki.org. The wiki audit (agent E) found that Trading Card's page says The Hook's discard does not count toward the player's discards, so Trading Card ignores forced discards (`ctx.forced_discard`, `joker_rounds.TradingCard`). Burnt Joker does respond to Hook discards per the wiki. Faceless Joker and Hit the Road are not yet checked on their pages, so they still see Hook discards; confirm each page. Delayed Gratification is not blocked by Hook discards (wiki), which the engine already does because Hook discards do not use `discards_left`. Status: Trading Card and Burnt checked; Faceless and Hit the Road open.

## Wiki checked 2026-12-06 (mechanics pass, D)

Pages at `https://balatrowiki.org/w/<Page>`, read through a page summary (not the raw page), so the wording is the summary's. "checked yes" means the summary states the rule; "open" means it does not.

| Item | Wiki rule | Page | Status |
|---|---|---|---|
| Blank | Does nothing. Its only role is to unlock Antimatter after 10 purchases (unseeded, non-Challenge runs). Can be bought repeatedly. | Blank | checked yes. Implemented: repeat buys recorded, no rule change. |
| Verdant Leaf | "All cards debuffed until 1 Joker sold." Only selling a Joker is addressed; destroying one is not. Cards added by Marble Joker are not debuffed (Certificate cards are). Burnt Joker works on debuffed cards. | Verdant_Leaf | checked yes (sale). Implemented: all hand cards and later draws are debuffed until a Joker is sold in the blind. The engine allows a sale during a blind only for this boss. Destruction does not lift it. Marble Joker exemption: open, not modelled. |
| Verdant Leaf and Matador | Matador trigger for Verdant Leaf: "if no Joker has been sold yet" (the wiki entry is quoted in row 41 of the wiki audit above; not re-fetched this pass). | Matador | checked yes (via row 41). Implemented as a debuffing blind: a played card debuffed triggers it, so the trigger ends with the sale. |
| Cerulean Bell | Forces one random card to stay selected. If no forced card is in hand after a play or discard, a new random one is chosen. It can be discarded, and another is then forced. | Cerulean_Bell | checked yes. Implemented: every play and discard must include the forced card. Pick uses the run's `cerulean_bell` stream (wiki silent on the draw). |
| Cerulean Bell, version | Changed in 0.9.3b from disabling the leftmost Joker. | Cerulean_Bell | checked yes (history only). |
| Illusion | Shop playing cards may have an enhancement and/or an edition. About 40% get an enhancement, about 20% an edition. Seals are not shown (bug in v1.0.1o). Hone and Glow Up do not change the edition odds. | Illusion | checked yes for the rule; the 40%/20% figures are from the summary, not a table. Implemented with the Standard pack percentages (shop.yaml). Seal bug: no seals in the shop. Illusion cannot be bought (unlock not tracked, see Petroglyph). |
| Magic Trick | Playing cards can be bought in the shop for $1 each. They appear as often as Planet or Tarot cards when no other voucher changes those rates. Playing cards without Illusion have no enhancement or edition. | Magic_Trick | checked yes for the price and that they are offered. Implemented with weight equal to the base Tarot weight (4) and `MAGIC_TRICK_COST` = 1. Open: whether Planet Merchant/Tarot Merchant raise the playing-card weight too (the wiki's "as often as" points both ways), and whether they take a random card slot (Overstock wording suggests they do; implemented as they do). |
| Liquidation | 50% off cards, packs and vouchers in the shop (Clearance Sale is 25%). Also reduces the sell value of owned Jokers and Consumables; prices rounded half down. Reroll costs unchanged. Egg and Gift Card gains are not reduced. | Liquidation | checked yes (50% and sell values). Implemented: sell values are half the discounted price, so Liquidation halves them. Open: the exact sell-value formula and its rounding are not on the page. Q-open: with Liquidation, a joker's sell value may not follow the buy price exactly. |
| Petroglyph | Lowers the ante by 1, costs 1 discard each round. Unlock: reach Ante 12 in a run. Needs Hieroglyph bought in the same run. The ante is lowered without ending antes, so The Pillar still works. | Petroglyph | checked yes (effect and the Hieroglyph requirement). Unlock: a profile condition, not tracked. Purchase is refused until it is tracked. Open: whether the unlock is per run or per profile on the real game (the page says "in a run"). |
| Upgraded vouchers generally | The Liquidation, Illusion and Petroglyph unlocks are run conditions on the wiki (10 vouchers redeemed in one run; Magic Trick's upgrade 20 cards; Ante 12). The game stores them per profile. | Voucher | open (profile vs run). Refused in the engine. |
| Hieroglyph | Already implemented (see section 13 of design.md and Q36). | Hieroglyph | not re-checked this pass. |

Checked and matching the engine: Blank, Liquidation's 50%, Petroglyph's effect and requirement, Magic Trick's $1 price, Verdant Leaf's and Cerulean Bell's rules as implemented above.

Open after this pass:
- **Q60. Verdant Leaf destruction.** Whether destroying (not selling) a Joker lifts the debuff. The wiki says "sold" only. Engine: sale only.
- **Q61. Marble Joker Stone cards under Verdant Leaf.** Not debuffed on the wiki. Not modelled (no Marble Joker debuff exemption).
- **Q62. Cerulean Bell's draw.** The forced card is drawn from a stream of our own (`cerulean_bell`). The wiki does not give the rule's randomness beyond "a random card".
- **Q63. Magic Trick weight.** Base Tarot weight (4) is used. Planet and Tarot Merchant effects on this weight are open.
- **Q64. Liquidation's sell-value formula.** The page gives no number; the engine uses half of the discounted price, rounded down with a minimum of $1.
- **Q65. Illusion and Petroglyph unlocks.** Not tracked, so these vouchers cannot be bought in a fresh profile. Their effects are tested by setting the voucher directly.

Follow-up from the coordinator (checked 2026-12-06, the same pass):

| Item | Wiki rule | Page | Status and change |
|---|---|---|---|
| Matador on non-scoring hands | "any hand that contains a debuffed card, or will not score, will trigger Matador": The Eye, Mouth and Psychic non-scoring plays trigger it. | Matador | checked yes. Changed: a void play now pays Matador's $8 per copy (engine `_void_money`). Other joker money is still zero on a void play. This settles Q40. |
| The Arm and Matador | Matador triggers for The Arm "if the played hand's level could be decreased", i.e. level 2 or higher. The Arm itself does nothing at level 1. | Matador, The_Arm | checked yes. Changed: `bosses.matador_triggered` requires the hand's level to be 2 or up. Q41 is updated: Arm is no longer "every hand". |
| Matador and debuffed cards | "Matador only triggers if the debuffed card is played and scored." | Matador | contradicts, not changed: the engine counts any played debuffed card, scoring or not. Needs the scoring cards passed to matador_triggered. Open. |
| Matador and Verdant Leaf | Triggers only while no Joker has been sold. | Matador | checked yes (see the table above). |
| Hieroglyph boss | "the Boss Blind doesn't change after Hieroglyph is purchased"; rerolling gives a new one. | Hieroglyph | checked yes. Changed: `vouchers._lower_ante` no longer redraws the boss or touches boss counts (Q36 is updated). |
| Hieroglyph ante 0 | "Ante 0 can be reached by purchasing a Hieroglyph on Ante 1." Ante -1 only in rare cases. Hands per round do not go below 1. | Hieroglyph | contradicts, not changed: the engine stops at ante 1. Reaching Ante 0 needs blind targets for ante 0, which antes.yaml does not have. Open. |

## Wiki checked 2026-12-06 (mechanics pass, A)

Enhancements, Glass, Lucky, Vampire and the jokers that read them. Each line: rule, page, checked.

- **Glass Card: X2 Mult when scored.** https://balatrowiki.org/w/Glass_Card. Checked: yes.
- **Glass Card: 1 in 4 chance to destroy after all scoring; retriggers do not reroll.** https://balatrowiki.org/w/Glass_Card. Checked: yes.
- **Glass Card: Oops! All 6s doubles the break chance (2 in 4).** https://balatrowiki.org/w/Glass_Card. Checked: yes.
- **Glass Card: breaking when held or discarded.** https://balatrowiki.org/w/Glass_Card. Status: open. The page ties breaking to scoring only; it does not say whether a held or discarded Glass card can break.
- **Glass Joker: gains X0.75 Mult per Glass card destroyed, starts at X1.** https://balatrowiki.org/w/Glass_Joker. Checked: yes.
- **Lucky Card: 1 in 5 for +20 Mult, 1 in 15 for $20, rolled separately.** https://balatrowiki.org/w/Lucky_Card. Checked: yes.
- **Lucky Card: effects apply when scored (not held).** https://balatrowiki.org/w/Lucky_Card. Checked: yes (scored); held effects not mentioned.
- **Lucky Card: each retrigger gives another roll.** https://balatrowiki.org/w/Lucky_Card. Status: open. The page implies it (Red Seal doubles the opportunities) but does not state it. Built as a reroll per repeat.
- **Lucky Cat: gains X0.25 per successful Lucky trigger; a card that succeeds on both Mult and money counts once.** https://balatrowiki.org/w/Lucky_Cat. Checked: yes.
- **Vampire: gains X0.1 per scoring enhanced card and removes that enhancement before the hand scores, so it does not count for that hand. Stone cards are affected.** https://balatrowiki.org/w/Vampire. Checked: yes.
- **Vampire: interaction with retriggers.** https://balatrowiki.org/w/Vampire. Status: open. The page is silent. Built so each repeat of a stripped card sees no enhancement (the strip happens once, before scoring).
- **Seltzer: retrigger all played cards for 10 hands; removed after the 10th is retriggered.** https://balatrowiki.org/w/Seltzer. Checked: yes. Built as destruction in on_hand_resolved, not at round end.
- **Gift Card: adds $1 of sell value to every Joker and every Consumable at end of round.** https://balatrowiki.org/w/Gift_Card. Checked: yes.
- **Bonus Card: +30 chips when scored.** https://balatrowiki.org/w/Bonus_Card. Checked: yes.
- **Steel Card: X1.5 Mult while held in hand.** https://balatrowiki.org/w/Steel_Card. Checked: yes.
- **Stone Card: +50 chips when scored; no rank or suit.** https://balatrowiki.org/w/Stone_Card. Checked: yes.
- **Gold Card: $3 if held in hand at end of round; Wild counts as any suit; Mult card +4 Mult.** https://balatrowiki.org/w/Enhancement (table). Checked: values yes for Gold, Wild and Mult. The "scored" trigger of Mult is only implied by the table, so it is open as an explicit rule.
- **Glass converted to Gold by Midas Mask: no break, and whether the Gold change is permanent.** Status: open. The wiki does not state either. The code reads the card after its edits, so a converted Glass card does not break.

## Wiki checked 2026-12-06 (mechanics pass, B)

Consumables and random picks. Each rule is marked "checked yes" (confirmed on the page named) or "open".

**Random picks and stream keys.** Consumable effects are actions, not hooks, so they draw directly from `RunState.rng` with one draw per pick, keyed by ante (the same design as the tarots). Joker hooks read their picks from the group seed (`joker_chance.roll` / `raw`, one `effect/ante=N` seed per hook group). Keys:
- Wheel of Fortune: `wheel_hit` (1 in 4, weights 3:1), `wheel_joker` (uniform over unedited jokers), `wheel_edition` (Foil 50, Holographic 35, Polychrome 15).
- Judgement: `judgement_rarity` (shop weights 70 / 25 / 5), `judgement_joker` (uniform over implemented jokers of that rarity, not owned; duplicates if none left).
- Wraith: `wraith_joker` (Rare, falling back to Common if every Rare is owned, then duplicates).
- The Soul: `soul_joker` (uniform over implemented Legendary jokers).
- Ankh: `ankh_copy` (uniform over all owned jokers).
- Hex: `hex_recipient` (uniform over unedited jokers).
- Ectoplasm: `ectoplasm_joker` (uniform over unedited jokers).
- Madness: group seed, keyed `madness` (fire() takes it modulo the eligible jokers).
- Riff-Raff: group seed, keyed `riff_raff|0` and `riff_raff|1` (uniform over implemented Common jokers).
- Sixth Sense and Seance: group seed, keyed `sixth_sense` and `seance` (uniform over `SPECTRAL_POOL`).
- Invisible Joker: one `effect/ante=N` seed drawn at the sale, keyed `invisible_copy`.
- Vagabond, Superposition, Hallucination, 8 Ball (RANDOM_TAROT): `tarot_create/ante=N`, unchanged.

**Rules checked on the wiki:**
- Wheel of Fortune adds an edition to a random Joker with a 1 in 4 chance; weights Foil 50%, Holographic 35%, Polychrome 15%; Negative is never added; jokers with any edition are not eligible; the card is used on a miss. Checked yes. https://balatrowiki.org/w/Wheel_of_Fortune
- Judgement creates a random Joker, rarity weights 70 / 25 / 5; never Legendary; needs a free joker slot. Checked yes. https://balatrowiki.org/w/Judgement
- Wraith creates a Rare Joker, sets money to $0 (also removes debt), needs a free slot. Checked yes. https://balatrowiki.org/w/Wraith
- Wraith with every Rare owned: the page says it creates a Common Joker, but the sentence is garbled. Implemented as Common. Open (confirm in game).
- Ankh copies a random Joker, destroys all other non-Eternal jokers, removes Negative from the copy, needs a free slot. Checked yes. https://balatrowiki.org/w/Ankh
- Ankh: Eternal jokers can be the copy target but are not destroyed. Checked yes (same page).
- Hex gives Polychrome to a random held Joker with no edition; destroys all other non-Eternal jokers. Checked yes. https://balatrowiki.org/w/Hex
- Ectoplasm gives Negative to a random Joker with no edition; hand size drops by 1 + the number of earlier uses in the run. Checked yes. https://balatrowiki.org/w/Ectoplasm
- The Soul: 3 in 1000 per Arcana or Spectral pack card; creates one random Legendary Joker; needs a free slot; the created joker is not Eternal. Checked yes. https://balatrowiki.org/w/The_Soul
- The Soul and Black Hole are excluded from random Spectral creation; every other Spectral is equally likely. Checked yes. https://balatrowiki.org/w/Spectral_Cards
- Sixth Sense: a single 6 as the first hand destroys the 6 after scoring (it still scores) and creates a Spectral (needs room). Checked yes. https://balatrowiki.org/w/Sixth_Sense. This settles mechanism Q33 on timing.
- Seance: a Straight Flush (Royal counts) creates a random Spectral (needs room). Checked yes. https://balatrowiki.org/w/Seance
- Riff-Raff creates 2 Common Jokers at blind selection (needs room); it can create undiscovered jokers. Checked yes. https://balatrowiki.org/w/Riff-Raff
- Riff-Raff: whether the choice is uniform is not stated. Open; uniform is the design choice.
- Riff-Raff may create duplicates of owned jokers. Open; the page does not say.
- Madness destroys another Joker at random; never itself; never Eternal when a non-Eternal exists; does not trigger on a Boss Blind. Checked yes. https://balatrowiki.org/w/Madness
- Invisible Joker duplicates a random Joker from the inventory, keeps scaling, edition (Negative removed), stickers; a copy of Invisible Joker resets to 0/2. Checked yes. https://balatrowiki.org/w/Invisible_Joker
- Invisible Joker: whether the pick can be the Invisible Joker itself is not stated. The sold joker is not in the pool, so it never is. Checked (inference).
- Vagabond creates a Tarot when a hand is played with $4 or less; needs a free slot. Checked yes. https://balatrowiki.org/w/Vagabond
- Vagabond and the tarot pool: the page does not list the pool. The pool is all tarots (open).
- Death: "If Death is used on a debuffed card, the converted card will be debuffed as well." The engine keeps the left (converted) card's debuff flag, so this holds. The page does not say the right card's debuff carries over; the engine does not copy it. Checked yes for the left card; the right-card case is open. https://balatrowiki.org/w/Death
- Death: the 0 or 1 selected card case is not stated; the engine requires 2. Open (silent).
- The Hanged Man destroys "up to 2" selected cards; zero is not stated, and the engine allows 1 to 2. Open (silent). https://balatrowiki.org/w/The_Hanged_Man
- Consumable chances in packs: The Soul at 3 in 1000 per Arcana or Spectral card, Black Hole at 3 in 1000 per Celestial card. The pack draw in `packs.py` is still uniform over the whole spectral list, so The Soul shows far more often there than the wiki's rate. Open: packs.py needs the rates.

**Open after this pass.** Wraith's Common fallback; Riff-Raff's selection and duplicates; the Invisible Joker's pick of Eternal targets; Vagabond's pool; the zero-card cases of Death and The Hanged Man; the pack rates for The Soul and Black Hole.

## Wiki checked 2026-12-06 (mechanics pass, C)

Rule, page, checked yes:
- Diet Cola: sell it to create a free Double Tag (tag gained through tags.gain_tag). https://balatrowiki.org/w/Diet_Cola. Checked yes.
- Luchador: sell during a Boss Blind to disable it; no effect if sold before the blind or when debuffed or Crimson-Heart-disabled; The Needle returns hands but keeps its requirement; The Wall and Violet Vessel drop to the standard boss requirement. https://balatrowiki.org/w/Luchador. Checked yes.
- Chicot: disables every Boss Blind's effect, requirement 2x base except The Needle (1x). https://balatrowiki.org/w/Chicot. Checked yes.
- Yorick: gains X1 Mult per 23 cards discarded, counted by card, no per-round reset. https://balatrowiki.org/w/Yorick. Checked yes.
- Canio: gains X1 Mult per face card destroyed, starting X1; Plant-debuffed face cards do not scale it. https://balatrowiki.org/w/Canio. Checked yes.
- Cartomancer: creates a random Tarot on blind select, needs a free consumable slot. https://balatrowiki.org/w/Cartomancer. Checked yes.
- Satellite: $1 at each round end per unique Planet used this run; Black Hole (a Spectral) excluded. https://balatrowiki.org/w/Satellite. Checked yes.
- Astronomer: Planet cards and Celestial packs in the shop cost $0; not other packs; not Planets from opened packs. https://balatrowiki.org/w/Astronomer. Checked yes.
- Perkeo: Negative copy of a random held consumable when the shop is left (not at the start of a shop); needs no room. https://balatrowiki.org/w/Perkeo. Checked yes.
- Baseball Card: each owned Uncommon joker gives X1.5 Mult (debuffed ones count); it does not count itself. https://balatrowiki.org/w/Baseball_Card. Checked yes.
- Credit Card: up to -$20 debt per card (copies stack); selling it while in debt blocks purchases until the debt is cleared. https://balatrowiki.org/w/Credit_Card. Checked yes.
- Showman: jokers may repeat in shop and packs; planets, tarots and spectrals already repeat. https://balatrowiki.org/w/Showman. Checked yes.
- Castle: suit changes every round, chosen weighted by the deck's suit composition (not the majority suit). https://balatrowiki.org/w/Castle. Checked yes.
- To Do List: the hand is picked from the hands a Planet can show; a secret hand counts once played this run. https://balatrowiki.org/w/To_Do_List. Checked yes.
- Trading Card: the wiki summary I read says The Hook's forced discards can trigger it. https://balatrowiki.org/w/Trading_Card. Checked yes, but the coordinator's note says the opposite. Not changed; see open.

Open rules:
- Trading Card and The Hook: conflicting reads (coordinator note says no trigger on forced discards; the wiki summary says it can trigger). Needs a direct read of the page before the code changes. Trading Card is unchanged.
- Luchador and Chicot stacking: the Chicot summary says several copies each disable the boss and "net benefits" follow. Implemented as a single boolean, since disabling is a yes/no state. Needs confirmation.
- Chicot and The Wall: the wiki says the requirement goes to 2x base. Implemented as the standard boss requirement (2x base, Needle kept at 1x).
- Luchador sold in a boss blind: implemented as a legal sale in the playing phase only when Verdant Leaf's sell rule does not apply (both use SellJoker); Luchador is not offered in a Verdant Leaf blind.
- Diet Cola copied by Blueprint or Brainstorm: a copy's sale does not create a tag (the wiki says it does). Not implemented.
- Perkeo: consumables have no edition in the engine. The Negative copy is a plain consumable id, added even with no free slot. Edition and slot accounting for Negative consumables are open.
- Canio and destruction paths: wired for Trading Card, The Hanged Man (hand and pack picks), and any path that passes through apply_fire. The random-destroy spectrals (Familiar, Grim, Incantation) and Glass breaks are not wired here; the wiki says both count.
- Showman and Buffoon packs: the wiki does not mention Buffoon packs, so they follow the same rule as other packs.
- Credit Card and rerolls: the wiki does not say whether rerolls may go into debt. Implemented: rerolls use the same floor as purchases.
- Yorick and hook discards: the counter includes The Hook's discards, as Ramen does. The wiki is silent.
- Satellite with the shop's Planet cards: counts planets used by any means that calls apply_planet (shop, pack, tag).
