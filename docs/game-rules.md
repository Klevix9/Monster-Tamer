## Basic rules

### Player rules:

1. A new player has no monsters until they choose their starter; after that a player always has at least 1 monster.  
2. A player can have a maximum of 50 monsters at the same time. With a full collection an encounter can still be won, but the reward is skipped.  
3. A new player starts with 0 monsters and chooses ONE starter, once: Flameling (mon-001), Aquaris (mon-002) or Stonehorn (mon-003), with IVs 7/7/7 so everyone starts the same. Every other monster is won in encounters.  
4. 

### Team rules:

1. A team has at least 1 and at most 4 monsters, all owned by the player.  
2. The same particular monster cannot be added more than once to an active roster. However the same type of monster, same species, same level etc, as long as there is no clash of ID's can be added as many times as the player wants to the maximum allowed.  
3. Up to 2 non-active teams can be created at a time and up to 1 active team.  
4. The first team you make is the active one. You can pick another one. If you delete the active team, your oldest other team becomes active. 

###   Monster rules:

1. When the hp hits 0, be that due to fighting, effects or whatever the case, the monster is replaced by the next one as the starting monster in the roster.  
2. Unless revived or through some other effect, dead monsters can not be used in battle or any other activity.  
3. Each monster will have the following characteristics: HP, attack, defence, speed, element(s), gender, IV(individual values), and 4 moves to choose from in battle (US-22, see EncounterRules).  

### Gameplay Rules:

1. An encounter ends after 10 minutes without a move (each turn restarts the timer); then the player is kicked from the encounter and the monster disappears.  
2. The player can only participate at 1 encounter at a time.  
3. 

### Account rules:

1. The account’s password must be comprised of at least 8 chars, 1 special char, and 1 digit.  
2. If more than 5 attempts have been made to login into a particular account, the login will be locked for the next 15 minutes.  
3. If the player has not been active for 60 consecutive minutes, the game will be automatically saved, the account automatically locked and sent back to the login screen.  
4. 

## Constants

| Constant | Value | Stories | Note |
| ----- | ----- | ----- | ----- |
| `TEAM_MIN_SIZE` | 1 monster | US-14, 15, 16 |  |
| `TEAM_MAX_SIZE` | 4 monsters | US-14, 15, 16 |  |
| `TEAM_ALLOW_DUPLICATE_MONSTER` | no | US-14, 16 | The same particular monster can’t appear twice in one team |
| `MAX_COLLECTION` | 50 monsters | US-12 | Full collection: no reward (Ownership answers 409 `collection_full`) |
| `MAX_SAVED_TEAMS` | 3 per player | US-14 | 1 active, 2 non-active |
| `STARTER_MONSTER_COUNT` | 0, a new player starts with an empty collection | US-06 |  |
| `STARTER_CHOICE` | 1 starter, chosen once | US-07 | one of mon-001, mon-002, mon-003 (`is_starter` in seed); IVs 7/7/7 |
| `NICKNAME` | 1-20 letters, digits, spaces, ' or - | US-13 | The only attribute a player may change |
| `FACTIONS` | Ember Order, Tide Circle, Stone Guard, Dusk Pact; chosen once | US-08 | No battle effect |
| `COLLECTION_ALLOW_DUPLICATES` | yes, shown as separate entries | US-09 | Can multiple instances of the same “species” be caught |
| `PASSWORD_MIN_LENGTH` | 8 chars, at least 1 special char \+ 1 digit | US-01 |  |
| `LOGIN_MAX_FAILED_ATTEMPTS` | 5 | US-02 |  |
| `LOGIN_LOCKOUT_DURATION` | 15 min | US-02 |  |
| `JWT_LIFETIME` | 60 min | US-05 | Expired login |
| `ENCOUNTER_TIMEOUT` | 10 min without a turn | US-18, 19, 22 | An encounter with no turn or resolve for this long expires |
| `MAX_TURNS` | 50 | US-19, 22 | No winner after 50 turns: the player loses |
| `MOVES_PER_MONSTER` | 4 | US-22 | Chosen each turn; the player's monster always acts first |
| `MAX_ACTIVE_ENCOUNTERS` | 1 per player | US-18 |  |
| `MONSTER_STATS` | HP, attack, defence, element(s), gender, IV(individual values) | US-11, 13 | Plus which stats US-13 lets players edit |
|  |  |  |  |
|  |  |  |  |
|  |  |  |  |

