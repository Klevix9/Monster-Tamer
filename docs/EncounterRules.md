# Encounter Rules

The backend decides win or lose. The player cannot send a result.

- **Turn by turn (US-22):** the player picks a move for the active monster each turn (`POST /runs/{id}/turns`). The server plays the turn.
- **Auto-battle (US-19):** `POST /runs/{id}/resolve` plays the remaining turns with the same rules, choosing the moves itself.

## 1. Encounter information

Each encounter stores:

- The encounter name.
- The wild monster.
- The difficulty (`enemy_scale`).
- The reward is the wild monster from the encounter.
- A copy of the player's team when the encounter starts.
- The random seed (made when the encounter starts, kept secret until it ends).
- The battle state after every turn (HP, active monster, chosen moves).

Difficulty values:

| Difficulty | `enemy_scale` |
|---|---:|
| Easy | 0.8 |
| Medium | 1.2 |
| Hard | 1.5 |
| Boss | 1.8 |
| Mega (end-game bosses) | 2.0 |

The wild monster must be in the monster list.

## 2. Monster stats

The battle uses these monster stats:

- HP 
- Attack
- Defence
- Speed (copied with the team, but it does not change the turn order)
- Elements
- Moves (up to 4 per species)
Gender does not affect the battle.

- Final stat = species stat + the monster's IV. 
Example: base HP 60 + HP IV 4 = 64.
- The wild monster's HP, attack, defence and speed are multiplied by the difficulty and rounded to the nearest whole number (0.5 goes up). Example: 65 x 1.5 = 97.5, so 98 HP.

## 3. Element bonuses

| Element | Beats | Is beaten by |
|---|---|---|
| Water | Fire | Earth, Lightning |
| Fire | Earth, Ice | Water |
| Earth | Water, Lightning | Fire, Ice |
| Ice | Earth, Fairy | Fire, Lightning |
| Lightning | Water, Ice | Earth, Fairy |
| Fairy | Dark, Lightning | Ice |
| Dark | nothing | Fairy |

No two elements beat each other.

| Match-up | Bonus |
|---|---:|
| Attacker's element beats the defender's element | x1.25 |
| Defender's element beats the attacker's element | x0.80 |
| Neither beats the other | x1.00 |

If a monster has two elements, calculate the bonus for each one and use the average. 
Example: bonuses(1.25 + 0.80) / 2 = 1.025.

Dark beats no element: a dark attack gets ×1.00, except ×0.80 against fairy (fairy beats dark).

## 4. Moves

Every species knows 4 moves (`SPECIES_MOVES` in `services/encounter/app/catalogue.py`).

| Move | Element | Power | Accuracy |
|---|---|---:|---:|
| Strike | neutral | 40 | 100% |
| Rush | neutral | 60 | 90% |
| Crushing Blow | neutral | 85 | 75% |
| Spark Burst / Splash Jet / Pebble Toss / Shade Claw | fire / water / earth / dark | 55 | 100% |
| Blaze Lunge / Riptide / Rockfall / Night Bite | fire / water / earth / dark | 75 | 85% |
| Inferno Ring / Deluge / Quake / Void Pulse | fire / water / earth / dark | 95 | 70% |
| Pixie Dust / Ice Shard / Static Jolt | fairy / ice / lightning | 55 | 100% |
| Moonbeam / Frost Fang / Thunder Fang | fairy / ice / lightning | 75 | 85% |
| Starfall / Blizzard / Thunderstorm | fairy / ice / lightning | 95 | 70% |

Stronger moves miss more often. The element bonus (section 3) uses the **move's** element against the defender's elements. Neutral moves always have bonus x1.00.

## 5. How a turn works

1. The first monster of the saved team starts.
2. Battle HP of a monster = final HP x 3.
3. The player chooses one move of the active monster. A move it does not know is refused (422) and nothing changes.
4. The wild monster chooses its move from the seed (label `<turn>:wild-move`).
5. The player's monster always acts first, then the wild monster (if it is still standing).
6. Each action: first the hit check (label `<turn>:<side>:hit`, hits if `U x 100 < accuracy`), then the damage.
7. If the wild monster's HP reaches 0, the player wins at once.
8. If the team monster's HP reaches 0, the next team monster comes in. It acts from the next turn.
9. If all team monsters are defeated, the player loses.
10. If there is no winner after 50 turns, the player loses.
11. Every turn gives the player 10 more minutes (section 8).
12. After the encounter all team monsters go back to full HP. Damage from the encounter is not kept.

Auto-battle picks, every turn, the move with the highest `power x accuracy x element bonus` (the first one on a tie).

## 6. Damage formula

`Damage = Attack x (Power / 50) x Element Bonus x Luck x 100 / (100 + Defender's Defence)`

- Round to the nearest whole number (0.5 goes up).
- A hit does at least 1 damage. A miss does 0.
- Luck is between 0.85 and 1.15: `Luck = 0.85 + 0.30 x U`, label `<turn>:team` or `<turn>:wild`.

Example: Flameling (attack 72) uses Blaze Lunge (power 75, fire) on Duskfang (dark, defence 75), luck 0.9911:
`72 x 1.5 x 1.00 x 0.9911 x 100 / 175 = 61.2`, so the damage is 61.

### Random numbers and the seed

1. When the encounter starts, the backend makes a seed of 16 random letters and numbers. It is not shown until the encounter has ended, so the player cannot predict hits.
2. All random values come from the seed.
3. To get a random value `U`:
   - Join the seed with a label, for example `a1b2c3d4e5f60004:1:team`.
   - Calculate the SHA256 hash of this text.
   - Take the first 8 characters of the hash and read them as a hexadecimal number.
   - Divide it by `0xFFFFFFFF`.
4. The same seed and the same chosen moves always give the same battle.

## 7. Rewards

1. If the player loses, there is no reward (US-12).
2. If the player wins, the player receives the wild monster.
3. If the collection is full, there is no reward.
4. A reward can only be given once for an encounter.

The new monster gets its IVs and gender from the seed. Each IV is from 0 to 10:

`IV = floor(U x 11)`

The labels: `reward:hp`, `reward:attack`, `reward:defence` and `reward:gender`.

For gender, if `U` of `reward:gender` is below 0.5 the monster is male, otherwise female.

## 8. Time and team rules

1. The encounter ends if the player does nothing for 10 minutes (each turn restarts the timer).
2. Then it fails and the wild monster disappears. The player loses nothing.
3. An ended encounter cannot be played or resolved again (409).
4. A turn is saved only if nobody played that turn in the meantime: the same turn sent twice counts once (409 `turn_conflict`).
5. The team is copied when the encounter starts. Changing the team later does not change the encounter.

## 9. Example

### Wild monster

The wild monster is Duskfang (Dark, speed 80), difficulty 1.5:

- HP: 65 x 1.5 = 97.5, so 98. Battle HP: 98 x 3 = 294.
- Attack: 90 x 1.5 = 135. Defence: 50 x 1.5 = 75. Speed: 80 x 1.5 = 120.

### Player's team

| Team monster | Element | Final HP/Attack/Defence | Speed | Battle HP |
|---|---|---|---:|---:|
| Flameling | Fire | 64/72/41 | 75 | 192 |
| Aquaris | Water | 71/61/63 | 50 | 213 |
| Stonehorn | Earth | 87/45/85 | 25 | 261 |

The team always acts first. Fire, water and earth neither beat dark nor lose to it, so every bonus is x1.00 and auto-battle picks each monster's 75-power move.

### Seed `a1b2c3d4e5f60004` (auto-battle)

| Turn | Team | Duskfang | HP after (team / Duskfang) |
|---:|---|---|---|
| 1 | Flameling: Blaze Lunge, 61 | Shade Claw, 114 | 78 / 233 |
| 2 | Blaze Lunge, 54 | Rush misses | 78 / 179 |
| 3 | Blaze Lunge, 62 | Night Bite misses | 78 / 117 |
| 4 | Blaze Lunge, 63 | Void Pulse, 191: Flameling faints, Aquaris comes in | 213 / 54 |
| 5 | Aquaris: Riptide misses | Void Pulse misses | 213 / 54 |
| 6 | Riptide, 55: Duskfang faints | (does not act) | 213 / 0 |

The player wins in 6 turns and gets Duskfang with IVs 6/3/5, female.

### Seed `0000000000000005` (auto-battle)

Same team, same Duskfang, different luck: Flameling faints in turn 3, Aquaris in turn 6 and Stonehorn in turn 9. Duskfang still has 58 HP. The player loses and gets no reward.

### Balance

With the 3 starters (IVs 5/5/5) and auto-battle, over 2,000 seeds: easy and medium encounters are always won, dusk-hunt about 88% and storm-coast about 75% of the time, the boss never. A team of the four strongest species wins every hard encounter and the boss about 89% of the time.

A new player has only the chosen starter (IVs 7/7/7). Alone, every starter wins every easy encounter (100%) and ember-cave and shadow-woods 84-99% of the time, so nobody gets stuck with one monster.

The fairy, ice and lightning encounters follow the same steps: easy ones are always won by a single starter; the hard ones are won 53-87% of the time by the 3 starters; their bosses are like volcano-lair.

**Mega bosses** (celestial-throne, eternal-winter, sky-tempest, scale 2.0) are the end of the game. Over 600 seeds each, with auto-battle:

| Team (IVs) | Seraphae | Glaciarch | Voltaryx |
|---|---:|---:|---:|
| 3 starters or the four rares (5/5/5) | 0-1% | 0-4% | 0-3% |
| The four old epics, mon-012..015 (5/5/5) | 25% | 35% | 46% |
| Four counters of its weakness (5/5/5) | 53% | 51% | 49% |
| The same counters (8/8/8) | 65% | 60% | 61% |

Counters used: Glacivern, Snowmane, Leviathor, Terrawyrm for Seraphae; Infernox, Thundris, Blazewing, Stormhound for Glaciarch; Terrawyrm, Sylvaria, Mossback, Glimmerwing for Voltaryx. So a strong team built against the boss's element wins about half the time without perfect IVs, and anything weaker loses. Each mega boss also has one move that beats the elements that counter it. The reward is the mega boss itself (rarity legendary, base stats about those of an epic).

## 10. Challenges between friends (US-27)

A challenge uses the same turn, damage and element rules with two player teams:

- the challenger's chosen team against the friend's **active** team, both as snapshots with their final stats;
- each turn the challenger's monster acts first, then the friend's; both pick the move with the best power x accuracy x bonus (like auto-battle);
- when a monster faints the next one of that team comes in and acts from the next turn;
- the team whose monsters all faint loses; after 50 turns with both teams standing it is a draw;
- the random values come from the challenge seed with the labels `<turn>:challenger` and `<turn>:opponent`, so a stored challenge can be replayed.

Nothing is rewarded or lost.
