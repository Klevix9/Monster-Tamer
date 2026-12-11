# Backlog: implementation status and traceability

Compact view of the Project backlog (full text, acceptance criteria and dependencies:
`Project_Backlog_with_criteria.xlsx`). **Red** and **yellow** stories are mandatory, **green** are optional.

Bruno folders: `account`, `historian` (component tests of that service), `monsters`, `ownership`
(component, and also run through the gateway), `integration` (whole backend through the gateway).
Unit tests are in `services/<name>/tests`.

| Story | Phase | Status | Endpoints (gateway) | Services | Tested by (Bruno) |
|---|---|---|---|---|---|
| US-01 register | red | done | `POST /auth/register` | account | `account` 01-08, `integration` 01-03 |
| US-02 log in | red | done | `POST /auth/token`, `POST /auth/login` | account | `account` 09-16, lockout 28-35, `integration` 04-05 |
| US-03 progress when I return | red | done | `GET /collection`, `/teams`, `/history` after a new login | account, ownership, encounter, historian | `integration` "Returning player" 48-51 |
| US-04 name and avatar | green | done | `PATCH /me` | account | `account` 20-24 |
| US-05 account data protected | yellow | done | tokens (RS256, 1 h), scrypt hashes, `GET /me`, `POST /auth/logout` | account (+ all, token check) | `account` 17-19, 25-27, `integration` 06-07, 54-55 |
| US-06 starter monsters | red | done | first `GET /collection` registers the player with an empty collection | ownership, monsters | `integration` 08, `ownership` 01-02 |
| US-07 choose my first monster | green | done | `GET/POST /collection/starter`; "first steps" card on the main menu | ownership, monsters | `integration` 09, `ownership` 03-06; `services/ownership/tests/test_starter_choice.py` |
| US-08 choose a faction | green | done | `GET/POST /me/faction`; badge on the main menu | account | `account` 36-40; `services/account/tests/test_faction.py` |
| US-09 view my monsters | red | done | `GET /collection` | ownership | `ownership` 01, 08, `integration` 08 |
| US-10 browse the catalogue | red | done | `GET /monsters` | monsters | `monsters` 01-04, `integration` 10 |
| US-11 monster details | red | done | `GET /monsters/{id}`, `/monsters/{id}/image` | monsters | `monsters` 05-09, `integration` 11 |
| US-12 reward in my collection | red | done | `POST /runs/{id}/resolve` (reward added by Ownership, `collection_full` skips it) | encounter, ownership | `integration` 30, 33, `ownership internal` 04-07 |
| US-13 customize monsters | green | done | `PATCH /collection/{owned_id}` (nickname only); rename on the monster details screen | ownership | `ownership` 25-29; `services/ownership/tests/test_nickname.py` |
| US-14 create a team | red | done | `POST /teams`, `POST /teams/{id}/activate` | ownership | `ownership` 12-13, 20-21, `integration` 12-13 |
| US-15 change or remove monsters | red | done | `PUT/DELETE /teams/{id}`; a run keeps its own snapshot | ownership, encounter | `ownership` 18-19, 23-24 |
| US-16 check a team | red | done | `POST /teams/validate` | ownership | `ownership` 09-11 |
| US-17 view encounters | red | done | `GET /encounters`, `GET /encounters/{id}` | encounter | `integration` 14-16 |
| US-18 start an encounter | red | done | `POST /encounters/{id}/runs` | encounter, ownership, monsters | `integration` 17-20 |
| US-19 resolve by the rules | red | done | `POST /runs/{id}/resolve` (no body allowed) | encounter | `integration` 28-32 |
| US-20 result details | red | done | `GET /runs/{id}` | encounter | `integration` 21, 32 |
| US-21 leave an encounter | green | done | `POST /runs/{id}/abandon` | encounter | `integration` 39-41 |
| US-22 choose actions | green | done | `POST /runs/{id}/turns` (player picks a move; `/resolve` auto-battles the rest); fight screen in the frontend | encounter, historian | `integration` 42-47; unit tests in `services/encounter/tests/test_battle.py`, `test_main.py` |
| US-23 my history | red | done | `GET /history` | historian | `historian` 11-16, `integration` 34, 36, 38 |
| US-24 history details | red | done | `GET /history/{run_id}` | historian | `historian` 17-22, `integration` 35, 37 |
| US-25 saved game protected | yellow | done | no write endpoint for collection or history; `/internal/*` blocked; result saved before side effects, retried; `tools/backup.sh` / `restore.sh` | all | `integration` 24-27, 52-53; unit tests of durable delivery in `services/encounter/tests/test_main.py` |
| US-26 friends | green | done | `GET/POST /me/friends`, `POST /me/friends/{id}/accept\|decline`, `DELETE /me/friends/{id}`; Friends screen | account | `account` 41-52, `integration` 59-60; `services/account/tests/test_friends.py` |
| US-27 challenge a friend | green | done | `POST /challenges`, `GET /challenges`, `GET /challenges/{id}`; Challenge button on the Friends screen | encounter, account, ownership, monsters | `integration` 56-66; `services/encounter/tests/test_main.py`, `test_battle.py` |
| US-28 simple interface | red | done | the frontend (separate container) | frontend | manual + browser run, see report |
| US-29 screens and navigation | red | done except criterion 3 | frontend | frontend | back button, failed screens show an error |
| US-30 main menu | red | done | frontend | frontend | |
| US-31 hover feedback | green | done | `frontend/style.css` (hover and keyboard focus styles) | frontend | manual, browser run |
| US-32 loading feedback | green | done | `guarded()` in `frontend/js/app.js`: buttons disabled, `aria-busy`, "Loading..." after 300 ms | frontend | manual, browser run |
| US-33 breadcrumbs | green | done | `#breadcrumbs` in the frontend, built from the screen trail | frontend | manual, browser run |

## Interpretations we chose

- **US-06:** a new player starts with 0 monsters; the first visit to the collection registers them (so registration does not depend on Ownership being up). Their first monster is the starter they choose (US-07).
- **US-07:** once, the player picks ONE starter (mon-001, 002 or 003), with IVs 7/7/7; it is their only monster until they win an encounter. A second choice is refused (409), a monster that is not a starter too (422). A full collection refuses it and the choice stays open.
- **US-08:** four factions (Ember Order, Tide Circle, Stone Guard, Dusk Pact, one per element), chosen once and stored in the account database. The game rules do not allow changing faction. A faction is the player's banner on the main menu; it has no effect in battles.
- **US-13:** the allowed attribute is the nickname (1-20 letters, digits, spaces, ' or -). Every other attribute (IVs, species, gender) cannot be changed: such a request is refused (400) and nothing changes. Someone else's monster: 403.
- **US-26:** friends are found by username. A request waits until the other player accepts or declines; if both ask each other, the second request accepts the first. Removing works from both sides and also cancels a request I sent.
- **US-27:** a challenge does not wait for the friend to be online: their **active team** defends and the server plays the battle at once with the encounter rules (both sides auto-pick moves, the challenger acts first, a draw after 50 turns). The result is stored once and both players see it in their challenge list. Nothing is won or lost, so a challenge is not in the history of encounters.
- **US-31:** every button, monster card, list row and choice reacts to the mouse (lighter, yellow border) and to the keyboard focus (yellow outline). Cards and rows can be reached with Tab and pressed with Enter or Space. Disabled buttons do not react.
- **US-32:** while a request runs every button is disabled and the page is `aria-busy`; if it takes longer than 300 ms a "Loading..." line with a spinner shows (the spinner stands still with reduced motion). Fast answers show nothing, so the page does not flicker.
- **US-33:** a breadcrumb line shows the way from the main menu to the current screen (e.g. Main menu / Teams / Team editor). Earlier steps are buttons that go straight back to that screen. Hidden on the login screen.
- **US-14:** "1 to 4 monsters"; the same owned monster cannot be twice in a team, two different owned monsters of one species can. Up to 3 teams, one of them active.
- **US-12 / full collection:** limit 50; with a full collection the run is still a success but the reward is skipped.
- **US-19 / expiry:** a run ends after 10 minutes without a turn or a resolve (each turn restarts the timer); then it is `expired` (counts as a failure, recorded in the history, nothing is lost).
- **US-25 criterion 3 (failure half-way):** the result is saved first in one atomic update; the reward and the history entry are delivered afterwards and retried. During an outage the run shows `reward.status = pending`; nothing is lost or duplicated (idempotent on `run_id`).
- **US-25 criterion 4 (restore):** `tools/backup.sh` / `tools/restore.sh` (pg_dump per database).
