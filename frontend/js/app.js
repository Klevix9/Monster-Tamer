// The Monster Tamer UI. It shows what the backend answers and sends the player's choices.
// It decides nothing: team rules, battle results and rewards all come from the API.
// Text from the API is always put in with textContent, never innerHTML.
import * as api from "./api.js";

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------
function el(tag, { cls = [], text = "", attrs = {} } = {}, ...children) {
  const node = document.createElement(tag);
  node.classList.add(...[].concat(cls).filter(Boolean));
  if (text) node.textContent = text;
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

// A card or row that acts like a button: clickable, reachable with Tab, and Enter/Space press it (US-31).
function onActivate(node, handler) {
  node.setAttribute("tabindex", "0");
  node.setAttribute("role", "button");
  node.addEventListener("click", handler);
  node.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); handler(event); }
  });
}

const messageBox = document.querySelector("#message");
function say(text = "", ok = false) {
  messageBox.textContent = text;
  messageBox.classList.toggle("hidden", !text);
  messageBox.classList.toggle("ok", ok);
}

// One request at a time: buttons are disabled while a request is running (no double clicks).
// US-32: if it takes longer than LOADING_AFTER_MS, a "Loading..." line shows (not before, so fast answers do not flicker).
let busy = false;
const LOADING_AFTER_MS = 300;
const loadingBox = document.querySelector("#loading");
function guarded(fn) {
  return async (...args) => {
    if (busy) return;
    busy = true;
    document.querySelectorAll("button").forEach((b) => (b.disabled = true));
    document.body.setAttribute("aria-busy", "true");
    const timer = setTimeout(() => loadingBox.classList.remove("hidden"), LOADING_AFTER_MS);
    try {
      await fn(...args);
    } catch (error) {
      if (error instanceof api.ApiError) {
        say(error.message);
        if (error.status === 401) await goToLogin();
      } else {
        console.error(error);
        say("Something unexpected happened.");
      }
    } finally {
      busy = false;
      clearTimeout(timer);
      loadingBox.classList.add("hidden");
      document.body.removeAttribute("aria-busy");
      document.querySelectorAll("button").forEach((b) => (b.disabled = false));
    }
  };
}

async function image(monsterId, size = 64) {
  const img = el("img", { attrs: { width: size, height: size, alt: monsterId } });
  api.monsterImage(monsterId).then((url) => (img.src = url)).catch(() => (img.alt = "(no image)"));
  return img;
}

let names = {}; // monster id -> name, from the catalogue
async function loadNames() {
  if (Object.keys(names).length) return;
  for (const m of await api.getMonsters()) names[m.id] = m.name;
}
const nameOf = (id) => names[id] || id;

// ---------------------------------------------------------------------------
// Screens
// ---------------------------------------------------------------------------
class Screen {
  constructor(selector, title) {
    this.element = document.querySelector(selector);
    this.title = title;
    this.hide();
  }
  async onShow() {}
  async show() {
    say();
    await this.onShow();
    this.resume();
  }
  resume() { this.element.classList.remove("hidden"); }
  hide() { this.element.classList.add("hidden"); }
}

const screens = {};
for (const [name, [selector, title]] of Object.entries({
  login: ["section#login", "Login"], main: ["section#main", "Main menu"],
  collection: ["section#collection", "Collection"], monster: ["section#monster-details", "Monster"],
  teams: ["section#teams", "Teams"], editor: ["section#team-editor", "Team editor"],
  encounters: ["section#encounters", "Encounters"], history: ["section#history", "History"],
  result: ["section#encounter-resolution", "Result"], battle: ["section#battle", "Battle"],
  friends: ["section#friends", "Friends"],
})) screens[name] = new Screen(selector, title);

let current = screens.login;
let trail = [];

// US-33: the way from the main menu to this screen. Earlier steps are buttons that go back to them.
const crumbs = document.querySelector("#breadcrumbs");
function showTrail() {
  crumbs.classList.toggle("hidden", current === screens.login);
  crumbs.replaceChildren(...trail.filter((s) => s !== screens.login).flatMap((s) => {
    const b = el("button", { cls: "crumb", text: s.title });
    b.addEventListener("click", guarded(() => backTo(s)));
    return [b, el("span", { text: " / ", attrs: { "aria-hidden": "true" } })];
  }), el("span", { cls: "crumb-here", text: current.title, attrs: { "aria-current": "page" } }));
}
async function backTo(screen) {
  while (trail.length && current !== screen) await back();
}
async function go(screen) {
  const previous = current;
  previous.hide();
  current = screen;
  try {
    await screen.show();
  } catch (error) {
    // the new screen could not be built (a request failed): show the old one again, with the error
    screen.hide();
    current = previous;
    previous.resume();
    throw error;
  }
  trail.push(previous);
  showTrail();
}
// like go(), but the current screen is not kept for "back" (a finished battle is not a place to return to)
async function replace(screen) {
  current.hide();
  current = screen;
  await screen.show();
  showTrail();
}
async function back(reload = false) {
  if (!trail.length) return;
  current.hide();
  current = trail.pop();
  if (reload) await current.show(); else { say(); current.resume(); }
  showTrail();
}
async function goToLogin() {
  current.hide();
  trail = [];
  names = {};
  current = screens.login;
  await screens.login.show();
  showTrail();
}
document.querySelectorAll("button.back-btn").forEach((b) => b.addEventListener("click", guarded(() => back())));

// ---------------------------------------------------------------------------
// Login and registration
// ---------------------------------------------------------------------------
const usernameInput = document.querySelector("#usrname-ipt");
const passwordInput = document.querySelector("#pwd-ipt");

screens.login.onShow = async () => { passwordInput.value = ""; };

document.querySelector("#login-form").addEventListener("submit", (event) => {
  event.preventDefault();
  guarded(async () => {
    await api.login(usernameInput.value.trim(), passwordInput.value);
    passwordInput.value = "";
    await go(screens.main);
    await resumeBattle();
  })();
});

document.querySelector("#register-btn").addEventListener("click", guarded(async () => {
  const username = usernameInput.value.trim();
  await api.register(username, passwordInput.value);
  await api.login(username, passwordInput.value);
  passwordInput.value = "";
  await go(screens.main);
  say("Welcome! Your first monsters are waiting in your collection.", true);
}));

// ---------------------------------------------------------------------------
// Main menu
// ---------------------------------------------------------------------------
screens.main.onShow = async () => {
  trail = [];
  await loadNames();
  const [me, faction, starter] = await Promise.all([api.getMe(), api.getFaction(), api.getStarterChoice()]);
  document.querySelector("#welcome").textContent = `Hello, ${me.display_name}!`;
  showFirstSteps(faction, starter);
};

// US-07 / US-08: the two one-time choices, shown on the main menu until they are made
function showFirstSteps(faction, starter) {
  const chosen = faction.options.find((o) => o.id === faction.faction);
  const badge = document.querySelector("#faction-badge");
  badge.classList.toggle("hidden", !chosen);
  if (chosen) badge.replaceChildren(el("span", { cls: ["tag", `el-${chosen.element}`], text: chosen.name }));

  document.querySelector("#faction-pick").classList.toggle("hidden", Boolean(chosen));
  document.querySelector("#faction-options").replaceChildren(...faction.options.map((o) => {
    const b = el("button", { cls: ["choice", `el-${o.element}`], text: `${o.name} (${o.element})` });
    b.addEventListener("click", guarded(async () => {
      showFirstSteps(await api.chooseFaction(o.id), starter);
      say(`You joined the ${o.name}.`, true);
    }));
    return b;
  }));

  document.querySelector("#starter-pick").classList.toggle("hidden", Boolean(starter.chosen));
  document.querySelector("#starter-options").replaceChildren(...starter.options.map((id) => {
    const b = el("button", { cls: "choice" }, el("span", { text: nameOf(id) }));
    image(id, 64).then((img) => b.prepend(img));
    b.addEventListener("click", guarded(async () => {
      await api.chooseStarter(id);
      showFirstSteps(faction, { ...starter, chosen: id });
      say(`${nameOf(id)} joined your collection!`, true);
    }));
    return b;
  }));

  document.querySelector("#first-steps").classList.toggle("hidden", Boolean(chosen && starter.chosen));
}
document.querySelector("#coll-btn").addEventListener("click", guarded(() => go(screens.collection)));
document.querySelector("#team-btn").addEventListener("click", guarded(() => go(screens.teams)));
document.querySelector("#enc-btn").addEventListener("click", guarded(() => go(screens.encounters)));
document.querySelector("#hist-btn").addEventListener("click", guarded(() => go(screens.history)));
document.querySelector("#friends-btn").addEventListener("click", guarded(() => go(screens.friends)));
document.querySelector("#logout-btn").addEventListener("click", guarded(async () => {
  await api.logout();
  await goToLogin();
}));

// ---------------------------------------------------------------------------
// Collection and monster details
// ---------------------------------------------------------------------------
let collection = []; // the player's owned monsters, loaded when the collection or the editor opens

// a monster's display name: its nickname (US-13) or the species name
const ownedName = (owned) => owned.nickname || nameOf(owned.monster_id);

function monsterCard(owned, onClick) {
  const card = el("div", { cls: "card" },
    el("span", { text: ownedName(owned) }),
    owned.nickname ? el("small", { text: nameOf(owned.monster_id) }) : "",
    el("span", { cls: "tag", text: `IV ${owned.ivs.hp}/${owned.ivs.attack}/${owned.ivs.defence}` }),
    el("span", { cls: "tag", text: `${owned.gender}, ${owned.source}` }));
  image(owned.monster_id, 80).then((img) => card.prepend(img));
  onActivate(card, onClick);
  return card;
}

screens.collection.onShow = async () => {
  await loadNames();
  collection = await api.getCollection();
  const grid = document.querySelector("#coll-grid");
  grid.replaceChildren(...collection.map((m) => monsterCard(m, guarded(async () => {
    await showMonster(m);
  }))));
};

async function showMonster(owned) {
  const details = await api.getMonster(owned.monster_id);
  const s = screens.monster;
  s.onShow = async () => {
    s.element.querySelector(".img-container").replaceChildren(await image(owned.monster_id, 160));
    s.element.querySelector(".name-container").textContent =
      owned.nickname ? `${owned.nickname} (${details.name})` : details.name;
    document.querySelector("#nickname-ipt").value = owned.nickname || "";
    shownMonster = { owned, details };
    const rows = [
      ["Elements", details.elements.join(", ")], ["Rarity", details.rarity],
      ["HP", `${details.stats.hp} (+${owned.ivs.hp} IV)`], ["Attack", `${details.stats.attack} (+${owned.ivs.attack} IV)`],
      ["Defence", `${details.stats.defence} (+${owned.ivs.defence} IV)`], ["Speed", details.stats.speed],
      ["Gender", owned.gender], ["Got it from", owned.source],
    ];
    s.element.querySelector(".stats-container").replaceChildren(
      ...rows.map(([k, v]) => el("tr", {}, el("th", { text: k }), el("td", { text: String(v) }))));
  };
  await go(s);
}

// US-13: rename the monster on the details screen
let shownMonster = null;
async function saveNickname(nickname) {
  const updated = await api.renameMonster(shownMonster.owned.owned_id, nickname);
  Object.assign(shownMonster.owned, updated);
  const { details } = shownMonster;
  document.querySelector("#monster-details .name-container").textContent =
    updated.nickname ? `${updated.nickname} (${details.name})` : details.name;
  document.querySelector("#nickname-ipt").value = updated.nickname || "";
  await screens.collection.onShow(); // the collection behind this screen shows the new name too
  say(updated.nickname ? `Renamed to ${updated.nickname}.` : "Nickname removed.", true);
}
document.querySelector("#nickname-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const value = document.querySelector("#nickname-ipt").value.trim();
  guarded(() => saveNickname(value || null))();
});
document.querySelector("#nickname-clear-btn").addEventListener("click", guarded(() => saveNickname(null)));

// ---------------------------------------------------------------------------
// Teams
// ---------------------------------------------------------------------------
screens.teams.onShow = async () => {
  await loadNames();
  const teams = await api.getTeams();
  const list = document.querySelector("#team-list");
  if (!teams.length) {
    list.replaceChildren(el("p", { text: "No teams yet. Make one to start an encounter." }));
    return;
  }
  list.replaceChildren(...teams.map((team) => {
    const members = el("div", { cls: "members" });
    team.members.forEach((m) => image(m.monster_id, 48).then((img) => members.append(img)));
    const row = el("div", { cls: "row" },
      el("span", {}, el("b", { text: team.name }), " ", team.active ? el("span", { cls: "tag", text: "active" }) : ""),
      members);
    onActivate(row, guarded(() => openEditor(team)));
    return row;
  }));
};

let editing = null; // {team, selected: [owned_id]}
async function openEditor(team) {
  editing = { team, selected: team ? team.members.map((m) => m.owned_id) : [] };
  await go(screens.editor);
}
document.querySelector("#new-team-btn").addEventListener("click", guarded(() => openEditor(null)));

const MAX_TEAM = 4; // TEAM_MAX_SIZE in docs/game-rules.md (the backend checks it too)
screens.editor.onShow = async () => {
  await loadNames();
  collection = await api.getCollection();
  const { team } = editing;
  document.querySelector("#team-name-ipt").value = team ? team.name : "";
  document.querySelector("#activate-team-btn").classList.toggle("hidden", !team || team.active);
  document.querySelector("#delete-team-btn").classList.toggle("hidden", !team);
  const hint = document.querySelector("#team-hint");
  const grid = document.querySelector("#team-selector");
  const refresh = () => {
    hint.textContent = `Pick 1 to ${MAX_TEAM} monsters, in the order they fight. Selected: ${editing.selected.length}`;
  };
  grid.replaceChildren(...collection.map((m) => {
    const card = monsterCard(m, () => {
      const at = editing.selected.indexOf(m.owned_id);
      if (at >= 0) editing.selected.splice(at, 1);
      else if (editing.selected.length < MAX_TEAM) editing.selected.push(m.owned_id);
      card.classList.toggle("selected", editing.selected.includes(m.owned_id));
      card.querySelector(".order")?.remove();
      if (editing.selected.includes(m.owned_id)) {
        card.append(el("span", { cls: ["tag", "order"], text: `#${editing.selected.indexOf(m.owned_id) + 1}` }));
      }
      refresh();
    });
    if (editing.selected.includes(m.owned_id)) {
      card.classList.add("selected");
      card.append(el("span", { cls: ["tag", "order"], text: `#${editing.selected.indexOf(m.owned_id) + 1}` }));
    }
    return card;
  }));
  refresh();
};

document.querySelector("#save-team-btn").addEventListener("click", guarded(async () => {
  const name = document.querySelector("#team-name-ipt").value.trim();
  if (!name) { say("Give the team a name."); return; }
  if (editing.team) await api.updateTeam(editing.team.team_id, name, editing.selected);
  else await api.createTeam(name, editing.selected);
  await back(true);
  say("Team saved.", true);
}));
document.querySelector("#delete-team-btn").addEventListener("click", guarded(async () => {
  await api.deleteTeam(editing.team.team_id);
  await back(true);
  say("Team deleted.", true);
}));
document.querySelector("#activate-team-btn").addEventListener("click", guarded(async () => {
  await api.activateTeam(editing.team.team_id);
  await back(true);
  say("Team is now active.", true);
}));

// ---------------------------------------------------------------------------
// Encounters: start a run, then ask the server to resolve it
// ---------------------------------------------------------------------------
const teamSelector = document.querySelector("#encounter-team-selector");
screens.encounters.onShow = async () => {
  await loadNames();
  const [teams, encounters] = await Promise.all([api.getTeams(), api.getEncounters()]);
  teamSelector.replaceChildren(...teams.map((t) => el("option", { text: t.name + (t.active ? " (active)" : ""), attrs: { value: t.team_id } })));
  const active = teams.find((t) => t.active);
  if (active) teamSelector.value = active.team_id;
  if (!teams.length) say("Make a team first (Teams menu).");
  document.querySelector("#encounters-list").replaceChildren(...encounters.map((enc) => {
    const row = el("div", { cls: "row" },
      el("span", {}, el("b", { text: enc.name }), " ", el("span", { cls: "tag", text: enc.difficulty }),
        el("br"), el("small", { text: enc.description }),
        el("br"), el("small", { text: `Wild: ${nameOf(enc.wild_monster_id)}. You win it if you win.` })));
    image(enc.wild_monster_id, 64).then((img) => row.append(img));
    onActivate(row, guarded(() => fight(enc)));
    return row;
  }));
};

const RUN_KEY = "monster-tamer-run"; // the battle in progress, so a page reload can pick it up again

async function fight(enc) {
  if (!teamSelector.value) { say("Make a team first (Teams menu)."); return; }
  let run;
  try {
    run = await api.startRun(enc.encounter_id, teamSelector.value);
  } catch (error) {
    // 409: a battle is still going on; open it if this tab knows it
    if (error instanceof api.ApiError && error.status === 409 && await resumeBattle()) return;
    throw error;
  }
  sessionStorage.setItem(RUN_KEY, run.run_id);
  await openBattle(run);
}

// ---------------------------------------------------------------------------
// Battle (US-22): the player picks a move, the server plays the turn.
// Everything shown here (HP, who fainted, what happened) comes from the server's answer.
// ---------------------------------------------------------------------------
let battleRun = null;
const shownSprites = { wild: null, mine: null };

function elementTags(elements) {
  return (elements || []).map((e) => el("span", { cls: ["tag", `el-${e}`], text: e }));
}

function setHp(fillId, textId, hp, max) {
  const pct = max ? Math.max(0, Math.round((100 * hp) / max)) : 0;
  const fill = document.querySelector(fillId);
  fill.style.width = `${pct}%`;
  fill.classList.toggle("mid", pct <= 50 && pct > 20);
  fill.classList.toggle("low", pct <= 20);
  document.querySelector(textId).textContent = `HP ${hp} / ${max}`;
}

async function setSprite(slot, selector, monsterId) {
  if (shownSprites[slot] === monsterId) return;
  shownSprites[slot] = monsterId;
  document.querySelector(selector).replaceChildren(await image(monsterId, 128));
}

function shake(selector) {
  const node = document.querySelector(selector);
  node.classList.remove("hit");
  void node.offsetWidth; // restart the animation
  node.classList.add("hit");
}

function describe(event, mine) {
  const who = event.side === "wild" ? `Wild ${nameOf(event.monster_id)}` : nameOf(event.monster_id);
  const lines = [`${who} used ${event.move_name}!`];
  if (!event.hit) lines.push("It missed!");
  else {
    if (event.effect === "strong") lines.push("It's very effective!");
    if (event.effect === "weak") lines.push("It's not very effective...");
    lines.push(`${event.damage} damage.`);
  }
  if (event.fainted) {
    lines.push(event.side === "team" ? `Wild ${nameOf(battleRun.wild.monster_id)} fainted!` : `${nameOf(mine)} fainted!`);
    if (event.next_monster_id) lines.push(`Go, ${nameOf(event.next_monster_id)}!`);
  }
  return lines.join(" ");
}

async function renderBattle(run) {
  // the monster that was fighting when this turn started (the one an enemy blow can knock out)
  let fighting = battleRun?.run_id === run.run_id ? battleRun.battle.team[battleRun.battle.active].monster_id : null;
  battleRun = run;
  const b = run.battle;
  const mine = b.team[b.active];
  const myMonster = run.team[b.active];
  document.querySelector("#battle-title").textContent = run.encounter_name;
  document.querySelector("#battle-turn").textContent = `Turn ${b.turn + 1} of ${b.max_turns} at most`;
  document.querySelector("#wild-name").textContent = `Wild ${nameOf(b.wild.monster_id)}`;
  document.querySelector("#wild-elements").replaceChildren(...elementTags(run.wild.elements));
  document.querySelector("#my-name").textContent = nameOf(mine.monster_id);
  document.querySelector("#my-elements").replaceChildren(...elementTags(myMonster.elements));
  setHp("#wild-hp-fill", "#wild-hp-text", b.wild.hp, b.wild.max_hp);
  setHp("#my-hp-fill", "#my-hp-text", mine.hp, mine.max_hp);
  await Promise.all([setSprite("wild", "#wild-sprite", b.wild.monster_id), setSprite("mine", "#my-sprite", mine.monster_id)]);

  document.querySelector("#bench").replaceChildren(...b.team.map((f, i) => el("span", {
    cls: ["tag", f.hp === 0 ? "fainted" : i === b.active ? "active" : "ready"],
    text: `${nameOf(f.monster_id)} ${f.hp}/${f.max_hp}`,
  })));

  const log = document.querySelector("#battle-log");
  if (!b.last_turn.length) log.replaceChildren(el("p", { text: `A wild ${nameOf(b.wild.monster_id)} appears! What will you do?` }));
  else log.replaceChildren(...b.last_turn.map((e) => {
    const line = el("p", { cls: e.side === "wild" ? "foe-line" : "my-line", text: describe(e, fighting ?? mine.monster_id) });
    if (e.side === "team") fighting = e.monster_id;
    else if (e.next_monster_id) fighting = e.next_monster_id;
    return line;
  }));

  document.querySelector("#move-buttons").replaceChildren(...b.moves.map((m) => {
    const button = el("button", { cls: ["move", `el-${m.element || "neutral"}`] },
      el("b", { text: m.name }), el("br"), el("small", { text: `${m.element || "neutral"} · power ${m.power} · ${m.accuracy}%` }));
    button.addEventListener("click", guarded(() => takeTurn(m.move_id)));
    return button;
  }));
}

async function openBattle(run) {
  await loadNames();
  shownSprites.wild = shownSprites.mine = null;
  screens.battle.onShow = () => renderBattle(run);
  await go(screens.battle);
}

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const STEP_MS = 1000; // between your attack and the wild monster's answer

// Replays one turn action by action, starting from the HP the screen showed before it.
async function playEvents(prev, run) {
  const p = prev.battle, b = run.battle;
  let wildHp = p.wild.hp, myHp = p.team[p.active].hp;
  const log = document.querySelector("#battle-log");
  log.replaceChildren();
  for (const [i, e] of b.last_turn.entries()) {
    if (i) await pause(STEP_MS);
    log.append(el("p", { cls: e.side === "wild" ? "foe-line" : "my-line", text: describe(e, p.team[p.active].monster_id) }));
    if (!e.hit) continue;
    if (e.side === "team") {
      wildHp = Math.max(0, wildHp - e.damage);
      setHp("#wild-hp-fill", "#wild-hp-text", wildHp, b.wild.max_hp);
      shake("#wild-sprite");
    } else {
      myHp = Math.max(0, myHp - e.damage);
      setHp("#my-hp-fill", "#my-hp-text", myHp, p.team[p.active].max_hp);
      shake("#my-sprite");
    }
  }
  if (b.last_turn.at(-1)?.fainted) await pause(STEP_MS); // let the faint sink in before the next monster or the result
}

async function afterTurn(run) {
  const prev = battleRun;
  // one turn further: replay it step by step (auto-battle jumps many turns and just shows the end)
  if (prev?.run_id === run.run_id && run.battle && run.battle.turn === prev.battle.turn + 1) await playEvents(prev, run);
  await renderBattle(run);
  if (run.status === "in_progress") return;
  sessionStorage.removeItem(RUN_KEY);
  await pause(900);
  await showResult(run);
}

// 409: the run moved on without us (timed out, or the same turn sent twice): show where it really is
async function battleAction(call) {
  try {
    await afterTurn(await call());
  } catch (error) {
    if (!(error instanceof api.ApiError && error.status === 409)) throw error;
    await afterTurn(await api.getRun(battleRun.run_id));
  }
}

const takeTurn = (moveId) => battleAction(() => api.playTurn(battleRun.run_id, moveId));

document.querySelector("#auto-btn").addEventListener("click", guarded(() => battleAction(() => api.resolveRun(battleRun.run_id))));
document.querySelector("#flee-btn").addEventListener("click", guarded(async () => {
  if (!window.confirm("Run away? The encounter counts as lost and you get no reward.")) return;
  await battleAction(() => api.abandonRun(battleRun.run_id));
}));

async function showResult(result) {
  const s = screens.result;
  s.onShow = async () => {
    const won = result.status === "success";
    const box = document.querySelector("#resolution-text");
    const title = { success: "VICTORY!", failure: "DEFEAT!", abandoned: "You ran away.", expired: "Time is up." }[result.status];
    const lines = [el("h2", { cls: won ? "win" : "lose", text: title || result.status })];
    if (result.outcome) {
      lines.push(el("p", { text: `${result.encounter_name}: ${result.outcome.rounds} turns, ${result.outcome.team_defeated} of your monsters fainted.` }));
      if (result.outcome.moves?.length) lines.push(el("p", { cls: "hint", text: `Your moves: ${result.outcome.moves.join(", ")}` }));
    }
    if (result.reward) {
      lines.push(el("p", { text: `You caught a ${nameOf(result.reward.monster_id)}!` }), await image(result.reward.monster_id, 96));
      if (result.reward.status === "pending") lines.push(el("p", { cls: "hint", text: "It is being added to your collection." }));
    }
    if (result.outcome) lines.push(el("p", { cls: "hint", text: `Battle seed: ${result.outcome.seed}` }));
    box.replaceChildren(...lines);
  };
  await replace(s);
}

// a battle that was going on when the page was reloaded
async function resumeBattle() {
  const runId = sessionStorage.getItem(RUN_KEY);
  if (!runId) return false;
  try {
    const run = await api.getRun(runId);
    if (run.status === "in_progress" && run.battle) { await openBattle(run); return true; }
  } catch { /* gone or not ours any more */ }
  sessionStorage.removeItem(RUN_KEY);
  return false;
}
document.querySelector("button.back-and-reload").addEventListener("click", guarded(() => back(true)));

// ---------------------------------------------------------------------------
// History
// ---------------------------------------------------------------------------
screens.history.onShow = async () => {
  await loadNames();
  const entries = await api.getHistory();
  const list = document.querySelector("#history-list");
  if (!entries.length) { list.replaceChildren(el("p", { text: "Nothing yet. Go and fight an encounter!" })); return; }
  list.replaceChildren(...entries.map((e) => {
    const row = el("div", { cls: "row" },
      el("span", {}, el("b", { text: e.encounter_name }), " ", el("span", { cls: ["tag", e.status === "success" ? "win" : "lose"], text: e.status }),
        el("br"), el("small", { text: new Date(e.ended_at).toLocaleString() })));
    if (e.reward_monster_id) image(e.reward_monster_id, 48).then((img) => row.append(img));
    onActivate(row, guarded(() => showEntry(e.run_id)));
    return row;
  }));
};

async function showEntry(runId) {
  const e = await api.getHistoryEntry(runId);
  const s = screens.result;
  s.onShow = async () => {
    const box = document.querySelector("#resolution-text");
    box.replaceChildren(
      el("h2", { text: e.encounter_name }),
      el("p", { text: `Result: ${e.status}` + (e.outcome ? ` after ${e.outcome.rounds} turns (seed ${e.outcome.seed})` : "") }),
      ...(e.outcome?.moves?.length ? [el("p", { text: `Your moves: ${e.outcome.moves.join(", ")}` })] : []),
      el("p", { text: `Your team: ${e.team.map((m) => `${nameOf(m.monster_id)} ${m.stats.hp}/${m.stats.attack}/${m.stats.defence}`).join(", ")}` }),
      el("p", { text: `Wild: ${nameOf(e.wild.monster_id)} ${e.wild.stats.hp}/${e.wild.stats.attack}/${e.wild.stats.defence}` }),
      el("p", { text: e.reward_monster_id ? `Reward: ${nameOf(e.reward_monster_id)}` : "No reward" }));
  };
  await go(s);
}

// ---------------------------------------------------------------------------
// Friends (US-26) and challenges (US-27): the friend's active team defends, the server plays it at once
// ---------------------------------------------------------------------------
const challengeTeam = document.querySelector("#challenge-team-selector");
let friendNames = {};

function friendRow(f, ...buttons) {
  return el("div", { cls: ["row", "friend"] },
    el("span", {}, el("b", { text: f.display_name }), " ", el("small", { text: `@${f.username}` })), el("span", {}, ...buttons));
}
function friendButton(text, call, done) {
  const b = el("button", { text });
  b.addEventListener("click", guarded(async () => { await call(); await screens.friends.show(); if (done) say(done, true); }));
  return b;
}

function challengeText(c) {
  // I am never in friendNames, so the one who is there is the other player
  const them = friendNames[c.challenger_id] || friendNames[c.opponent_id] || "a former friend";
  return `${c.result === "won" ? "Won" : c.result === "lost" ? "Lost" : "Draw"} against ${them} in ${c.rounds} turns`;
}

screens.friends.onShow = async () => {
  await loadNames();
  const [friends, teams, challenges] = await Promise.all([api.getFriends(), api.getTeams(), api.getChallenges()]);
  friendNames = Object.fromEntries([...friends.friends, ...friends.incoming, ...friends.outgoing].map((f) => [f.player_id, f.display_name]));
  challengeTeam.replaceChildren(...teams.map((t) => el("option", { text: t.name + (t.active ? " (active)" : ""), attrs: { value: t.team_id } })));
  const active = teams.find((t) => t.active);
  if (active) challengeTeam.value = active.team_id;

  document.querySelector("#friend-requests").replaceChildren(
    ...friends.incoming.map((f) => friendRow(f,
      friendButton("Accept", () => api.acceptFriend(f.player_id), `You and ${f.display_name} are now friends.`),
      friendButton("Decline", () => api.declineFriend(f.player_id)))),
    ...friends.outgoing.map((f) => friendRow(f, el("small", { text: "waiting for an answer " }),
      friendButton("Cancel", () => api.removeFriend(f.player_id)))));

  const list = document.querySelector("#friend-list");
  if (!friends.friends.length) list.replaceChildren(el("p", { text: "No friends yet. Add one by username." }));
  else list.replaceChildren(...friends.friends.map((f) => {
    const fightBtn = el("button", { text: "Challenge" });
    fightBtn.addEventListener("click", guarded(async () => {
      if (!challengeTeam.value) { say("Make a team first (Teams menu)."); return; }
      const c = await api.challenge(f.player_id, challengeTeam.value);
      await screens.friends.show();
      say(challengeText(c) + ".", c.result === "won");
    }));
    return friendRow(f, fightBtn, friendButton("Remove", () => api.removeFriend(f.player_id)));
  }));

  document.querySelector("#challenge-list").replaceChildren(...(challenges.length ? challenges.map((c) =>
    el("div", { cls: "row" }, el("span", {},
      el("span", { cls: ["tag", c.result === "won" ? "win" : c.result === "lost" ? "lose" : "draw"], text: c.result }), " ",
      challengeText(c), el("br"),
      el("small", { text: `${c.challenger_team.map((m) => nameOf(m.monster_id)).join(", ")} vs ${c.opponent_team.map((m) => nameOf(m.monster_id)).join(", ")} · ${new Date(c.created_at).toLocaleString()}` }))))
    : [el("p", { text: "No challenges yet." })]));
};

document.querySelector("#friend-form").addEventListener("submit", (event) => {
  event.preventDefault();
  guarded(async () => {
    const input = document.querySelector("#friend-ipt");
    const name = input.value.trim();
    if (!name) return;
    const friends = await api.addFriend(name);
    input.value = "";
    await screens.friends.show();
    say(friends.friends.some((f) => f.username.toLowerCase() === name.toLowerCase()) ? "You are now friends." : "Request sent.", true);
  })();
});

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
if (api.isLoggedIn()) {
  guarded(async () => { current = screens.login; await go(screens.main); await resumeBattle(); })();
} else {
  screens.login.show();
}
