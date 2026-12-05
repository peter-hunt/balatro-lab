# Boss blinds

**Implementation status (2026-12-04).** Done: the boss of each ante is drawn when the ante starts (`blinds.assign_boss`), using the fewest-appearances rule and the Showdown pool at antes 8, 16, and so on; each boss sets its own target; the boss is shown before it is played; Director's Cut and Retcon rerolls; the Boss Tag reroll. Boss rules are in `src/balatro/bosses.py`. Implemented: all 23 regular bosses (The Wall has no rule beyond its 4x target), and the showdown bosses Amber Acorn, Crimson Heart and Violet Vessel (Violet has no rule beyond its 6x target). Verdant Leaf and Cerulean Bell are implemented (2026-12-06; the sale of a Joker is allowed in the blind only for Verdant Leaf, and the forced card is kept by `bosses.ensure_forced`). Every boss blind is now implemented. Decisions where the wiki is silent are noted in `bosses.py`.

Reference for the boss blinds, taken from balatrowiki.org ([Blinds and Antes](https://balatrowiki.org/w/Blinds_and_Antes), and each blind's own page), fetched 2026-12-04. Data for these blinds is in [blinds.yaml](../src/balatro/data/blinds.yaml); the effect keys are listed in [design.md](design.md) (section on boss effects). Small and Big Blinds, and skipping them, are in [tags.md](tags.md).

## 1. How a boss blind is chosen

- Each Ante has three blinds in order: Small, Big, then one **Boss Blind**. Boss blinds must always be played.
- The boss is picked at random at the start of each Ante. Only bosses whose minimum Ante has been reached are eligible (the "min ante" column below; `null` means any Ante). Ante 1 (and any Ante below 1) has only 8 possible bosses.
- Among the eligible bosses, only those with the **fewest appearances so far** can be picked. So no boss repeats until every eligible boss has appeared at least once, whether by being defeated or by being rerolled.
- Showdown Blinds are a separate group. They appear only at Ante 8 (and at Antes 16, 24 and 32 in Endless Mode). See section 3.

## 2. Changing the boss

- **Director's Cut** (voucher): reroll the Boss Blind once per Ante, for $10 per roll.
- **Retcon** (voucher): reroll the Boss Blind unlimited times, for $10 per roll.
- Rerolling at Ante 8, 16, 24 and so on always gives a Showdown Blind. Other Antes always give a normal boss.
- **Luchador** (Joker) and **Chicot** (Joker) disable a boss's effect. For The Wall and Violet Vessel, disabling also restores the normal 2x score. The Needle keeps its normal 1x score when disabled. Showdown Blinds can be disabled too.

## 3. Boss table

Score is the multiple of the Ante's base chips. Reward is the money paid for beating the blind. Matador is whether Matador triggers the boss effect (from the wiki's table).

| Boss | Min ante | Score | Reward | Matador | Effect | Notes from the wiki |
|---|---|---|---|---|---|---|
| The Hook | Any | 2x | $5 | No | Discards 2 random cards from hand after each hand played. | Cards held in hand (Blue Seal, Steel, Gold, Baron, Shoot the Moon) cannot be relied on. Discards can trigger Mail-In Rebate, Hit the Road, Castle, and Trading Card (if one card is held). |
| The Ox | 6 | 2x | $5 | Yes | Playing your most played hand sets money to $0. | The most played hand is fixed when the Ante starts. Only the scoring hand counts, so a Straight Flush does not trigger a Flush or Straight Ox. Royal Flush is not a separate hand. |
| The House | 2 | 2x | $5 | No | The first hand is drawn face down. | Smaller hand size means fewer face-down cards. Sort and Tarot/Spectral previews can reveal them. |
| The Wall | 2 | 4x | $5 | No | Extra large blind. | Chicot and Luchador remove the extra size. Loyalty Card and Campfire are strong here. |
| The Wheel | 2 | 2x | $5 | No | Each card drawn has a 1 in 7 chance to be face down. | Random, so favour builds that score without a specific hand. |
| The Arm | 2 | 2x | $5 | Yes | Playing a hand decreases its level by 1 (not below level 1). | Triggers before scoring. The level loss is permanent, not just for this blind. |
| The Club | Any | 2x | $5 | Yes | All Club cards are debuffed. | Debuffed cards score no chips and no card effects. |
| The Fish | 2 | 2x | $5 | No | Cards drawn face down after each hand played. | The cards drawn in place of the played ones are face down. |
| The Psychic | Any | 2x | $5 | Yes | Must play exactly 5 cards. | Not all 5 need to score; playing fewer than 5 scores nothing. |
| The Goad | Any | 2x | $5 | Yes | All Spade cards are debuffed. | |
| The Water | 2 | 2x | $5 | No | Start the blind with 0 discards. | |
| The Window | Any | 2x | $5 | Yes | All Diamond cards are debuffed. | |
| The Manacle | Any | 2x | $5 | No | Hand size -1 for this blind. | Example: 8 becomes 7. |
| The Eye | 3 | 2x | $5 | Yes | No hand type may repeat within the blind. | A repeated hand type scores nothing, shows "Not allowed!", and sets Chips and Mult to 0, wasting the hand. |
| The Mouth | 2 | 2x | $5 | Yes | Only the hand type played first in the blind can be played. | Other hand types score nothing, show "Not allowed!", and set Chips and Mult to 0. |
| The Plant | 4 | 2x | $5 | Yes | All face cards are debuffed. | Includes Pareidolia-affected cards. Disabled in the Mad World challenge. |
| The Serpent | 5 | 2x | $5 | No | After each play or discard, always draw 3 cards. | |
| The Pillar | Any | 2x | $5 | Yes | Cards played earlier in this Ante are debuffed. | Hieroglyph and Petroglyph do not clear the debuff. |
| The Needle | 2 | 1x | $5 | No | Play only 1 hand this blind. | Score is 1x, not 2x. Troubadour cannot reduce hands below 1. |
| The Head | Any | 2x | $5 | Yes | All Heart cards are debuffed. | |
| The Tooth | 3 | 2x | $5 | No | Lose $1 per card played, including unscored cards. | Can push you into debt, even with Credit Card. |
| The Flint | 2 | 2x | $5 | Yes | Base Chips and Mult are halved. | Results are rounded up. Without scoring Jokers it removes about 75% of a hand's score. |
| The Mark | 2 | 2x | $5 | No | All face cards are drawn face down. | Strength or Death only briefly reveal a face-down card. |

Source: the wiki's per-blind pages (for example [The Hook](https://balatrowiki.org/w/The_Hook), [The Ox](https://balatrowiki.org/w/The_Ox), [The Wall](https://balatrowiki.org/w/The_Wall)).

There are 23 regular bosses. 12 are marked Matador-compatible: The Ox, The Arm, The Club, The Psychic, The Goad, The Window, The Eye, The Mouth, The Plant, The Pillar, The Head and The Flint.

## 4. Showdown Blinds

Showdown Blinds appear only at Ante 8 in a normal run. They are otherwise like regular bosses: they can be rerolled, and Luchador and Chicot disable them. Reward is $8 each.

| Showdown blind | Score | Matador | Effect | Notes from the wiki |
|---|---|---|---|---|
| Amber Acorn | 2x | No | Flips all Jokers face down and shuffles them into random positions. | Banned in the Jokerless challenge. |
| Verdant Leaf | 2x | Yes | All cards are debuffed until 1 Joker is sold. | Banned in the Non-Perishable, Typecast and Jokerless challenges. |
| Violet Vessel | 6x | No | Very large blind. | Chicot or Luchador return it to 2x. |
| Crimson Heart | 2x | No | Debuffs one random Joker every hand. It never picks the same Joker twice in a row, unless it is your only Joker. | Already-debuffed Jokers (Perishable) are never chosen. On the winning hand it debuffs a Joker until the next shop, so end-of-round Jokers (Golden Joker, Cloud 9, Egg, Gift Card, Rocket, Invisible Joker, Campfire, Hit the Road, Gros Michel, Cavendish, Popcorn, Turtle Bean) can misfire. |
| Cerulean Bell | 2x | No | Forces one random playing card to always be selected. If no forced card is in hand after a play or discard, a new one is chosen. | The Hanged Man can destroy the forced card. Death and Cryptid create "quantum" copies that cannot be deselected until a discard or play. |

The five Showdown Blinds have symbols based on alternate playing-card suits: Hearts, Bells, Acorns, Leaves and Vessels.

## 5. Ante scaling

The score a boss needs is the Ante's base chips times the multiplier above (for example, The Wall at Ante 2 needs 4 × 800 = 3,200 base; Violet Vessel at Ante 8 needs 6 × 50,000 = 300,000). The base chip table is in [antes.yaml](../src/balatro/data/antes.yaml) and is checked in [wiki_review.md](wiki_review.md).
