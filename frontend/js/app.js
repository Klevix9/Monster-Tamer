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

const messageBox = document.querySelector("#message");
function say(text = "", ok = false) {
  messageBox.textContent = text;
  messageBox.classList.toggle("hidden", !text);
  messageBox.classList.toggle("ok", ok);
}

// One request at a time: buttons are disabled while a request is running (no double clicks).
let busy = false;
function guarded(fn) {
  return async (...args) => {
    if (busy) return;
    busy = true;
    document.querySelectorAll("button").forEach((b) => (b.disabled = true));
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
  constructor(selector) {
    this.element = document.querySelector(selector);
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
for (const [name, selector] of Object.entries({
  login: "section#login", main: "section#main", collection: "section#collection",
  monster: "section#monster-details", teams: "section#teams", editor: "section#team-editor",
  encounters: "section#encounters", history: "section#history", result: "section#encounter-resolution",
})) screens[name] = new Screen(selector);

let current = screens.login;
let trail = [];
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
}
async function back(reload = false) {
  if (!trail.length) return;
  current.hide();
  current = trail.pop();
  if (reload) await current.show(); else { say(); current.resume(); }
}
async function goToLogin() {
  current.hide();
  trail = [];
  names = {};
  current = screens.login;
  await screens.login.show();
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
  const me = await api.getMe();
  document.querySelector("#welcome").textContent = `Hello, ${me.display_name}!`;
};
document.querySelector("#coll-btn").addEventListener("click", guarded(() => go(screens.collection)));
document.querySelector("#team-btn").addEventListener("click", guarded(() => go(screens.teams)));
document.querySelector("#enc-btn").addEventListener("click", guarded(() => go(screens.encounters)));
document.querySelector("#hist-btn").addEventListener("click", guarded(() => go(screens.history)));
document.querySelector("#logout-btn").addEventListener("click", guarded(async () => {
  await api.logout();
  await goToLogin();
}));

// ---------------------------------------------------------------------------
// Collection and monster details
// ---------------------------------------------------------------------------
let collection = []; // the player's owned monsters, loaded when the collection or the editor opens

function monsterCard(owned, onClick) {
  const card = el("div", { cls: "card" },
    el("span", { text: nameOf(owned.monster_id) }),
    el("span", { cls: "tag", text: `IV ${owned.ivs.hp}/${owned.ivs.attack}/${owned.ivs.defence}` }),
    el("span", { cls: "tag", text: `${owned.gender}, ${owned.source}` }));
  image(owned.monster_id, 80).then((img) => card.prepend(img));
  card.addEventListener("click", onClick);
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
    s.element.querySelector(".name-container").textContent = details.name;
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
    row.addEventListener("click", guarded(() => openEditor(team)));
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
    row.addEventListener("click", guarded(() => fight(enc)));
    return row;
  }));
};

async function fight(enc) {
  if (!teamSelector.value) { say("Make a team first (Teams menu)."); return; }
  const run = await api.startRun(enc.encounter_id, teamSelector.value);
  const result = await api.resolveRun(run.run_id);
  const s = screens.result;
  s.onShow = async () => {
    const won = result.status === "success";
    const box = document.querySelector("#resolution-text");
    const lines = [el("h2", { cls: won ? "win" : "lose", text: won ? "VICTORY!" : "DEFEAT!" }),
      el("p", { text: `${enc.name}: ${result.outcome.rounds} rounds, ${result.outcome.team_defeated} of your monsters fainted.` })];
    if (result.reward) {
      lines.push(el("p", { text: `You won a ${nameOf(result.reward.monster_id)}!` }), await image(result.reward.monster_id, 96));
      if (result.reward.status === "pending") lines.push(el("p", { cls: "hint", text: "It is being added to your collection." }));
    }
    lines.push(el("p", { cls: "hint", text: `Battle seed: ${result.outcome.seed}` }));
    box.replaceChildren(...lines);
  };
  await go(s);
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
    row.addEventListener("click", guarded(() => showEntry(e.run_id)));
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
      el("p", { text: `Result: ${e.status}` + (e.outcome ? ` after ${e.outcome.rounds} rounds (seed ${e.outcome.seed})` : "") }),
      el("p", { text: `Your team: ${e.team.map((m) => `${nameOf(m.monster_id)} ${m.stats.hp}/${m.stats.attack}/${m.stats.defence}`).join(", ")}` }),
      el("p", { text: `Wild: ${nameOf(e.wild.monster_id)} ${e.wild.stats.hp}/${e.wild.stats.attack}/${e.wild.stats.defence}` }),
      el("p", { text: e.reward_monster_id ? `Reward: ${nameOf(e.reward_monster_id)}` : "No reward" }));
  };
  await go(s);
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
if (api.isLoggedIn()) {
  guarded(async () => { current = screens.login; await go(screens.main); })();
} else {
  screens.login.show();
}
