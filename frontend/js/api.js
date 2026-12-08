// All calls to the backend. The frontend only talks to the HTTPS gateway; it has no game logic:
// results, rewards and team rules are decided by the backend.
const GATEWAY = "https://localhost:8443";

// The login token lives in sessionStorage (gone when the tab closes). Tokens last 1 hour.
let token = sessionStorage.getItem("token");

export function isLoggedIn() {
  return token !== null;
}

function forgetToken() {
  token = null;
  sessionStorage.removeItem("token");
  for (const url of imageCache.values()) URL.revokeObjectURL(url);
  imageCache.clear();
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// Turns any error body into one sentence a player can read.
function errorMessage(status, data) {
  if (data && Array.isArray(data.violations)) {
    return data.violations.map((v) => v.message).join(" "); // team rule errors
  }
  if (data && data.message) return data.message; // our {error, message}
  if (data && data.error_description) return data.error_description; // OAuth2 errors
  if (status === 401) return "Please log in again.";
  if (status === 503) return "The server is busy, please try again in a moment.";
  return `Something went wrong (error ${status}).`;
}

async function send(method, path, { json, form } = {}) {
  const headers = {};
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  }
  if (form !== undefined) {
    headers["Content-Type"] = "application/x-www-form-urlencoded";
    body = new URLSearchParams(form);
  }
  if (token) headers["Authorization"] = `Bearer ${token}`;
  try {
    return await fetch(GATEWAY + path, { method, headers, body });
  } catch {
    throw new ApiError(0, "Can't reach the server. Is the backend running and its certificate trusted?");
  }
}

async function request(method, path, options) {
  const response = await send(method, path, options);
  if (response.status === 401 && token) forgetToken(); // expired or logged out
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, errorMessage(response.status, data));
  return data;
}

// ---- Account ---------------------------------------------------------------
export async function login(username, password) {
  const data = await request("POST", "/auth/token", {
    form: { grant_type: "password", username, password },
  });
  token = data.access_token;
  sessionStorage.setItem("token", token);
}

export const register = (username, password) => request("POST", "/auth/register", { json: { username, password } });
export const getMe = () => request("GET", "/me");
export const getFaction = () => request("GET", "/me/faction");
export const chooseFaction = (faction) => request("POST", "/me/faction", { json: { faction } });

export async function logout() {
  try {
    await request("POST", "/auth/logout");
  } finally {
    forgetToken();
  }
}

// ---- Monsters --------------------------------------------------------------
export const getMonsters = () => request("GET", "/monsters");
export const getMonster = (id) => request("GET", `/monsters/${encodeURIComponent(id)}`);

// <img src> cannot send the Authorization header, so images are fetched and shown from a blob URL.
const imageCache = new Map();
export async function monsterImage(id) {
  if (imageCache.has(id)) return imageCache.get(id);
  const response = await send("GET", `/monsters/${encodeURIComponent(id)}/image`);
  if (!response.ok) throw new ApiError(response.status, "Could not load the image.");
  const url = URL.createObjectURL(await response.blob());
  imageCache.set(id, url);
  return url;
}

// ---- Ownership -------------------------------------------------------------
export const getCollection = () => request("GET", "/collection");
export const renameMonster = (ownedId, nickname) => request("PATCH", `/collection/${ownedId}`, { json: { nickname } });
export const getStarterChoice = () => request("GET", "/collection/starter");
export const chooseStarter = (monsterId) => request("POST", "/collection/starter", { json: { monster_id: monsterId } });
export const getTeams = () => request("GET", "/teams");
export const createTeam = (name, members) => request("POST", "/teams", { json: { name, members } });
export const updateTeam = (id, name, members) => request("PUT", `/teams/${id}`, { json: { name, members } });
export const deleteTeam = (id) => request("DELETE", `/teams/${id}`);
export const activateTeam = (id) => request("POST", `/teams/${id}/activate`);

// ---- Encounters ------------------------------------------------------------
export const getEncounters = () => request("GET", "/encounters");
export const startRun = (encounterId, teamId) =>
  request("POST", `/encounters/${encodeURIComponent(encounterId)}/runs`, { json: { team_id: teamId } });
export const resolveRun = (runId) => request("POST", `/runs/${runId}/resolve`); // no body: the server decides
export const getRun = (runId) => request("GET", `/runs/${runId}`);
// US-22: only the chosen move is sent; the server plays the turn and returns the new battle state
export const playTurn = (runId, moveId) => request("POST", `/runs/${runId}/turns`, { json: { move_id: moveId } });
export const abandonRun = (runId) => request("POST", `/runs/${runId}/abandon`);

// ---- History ---------------------------------------------------------------
// US-26/27: friends (Account) and challenges (Encounter)
export const getFriends = () => request("GET", "/me/friends");
export const addFriend = (username) => request("POST", "/me/friends", { json: { username } });
export const acceptFriend = (id) => request("POST", `/me/friends/${id}/accept`);
export const declineFriend = (id) => request("POST", `/me/friends/${id}/decline`);
export const removeFriend = (id) => request("DELETE", `/me/friends/${id}`);
export const challenge = (opponentId, teamId) =>
  request("POST", "/challenges", { json: { opponent_id: opponentId, team_id: teamId } });
export const getChallenges = () => request("GET", "/challenges");

export const getHistory = () => request("GET", "/history?limit=100");
export const getHistoryEntry = (runId) => request("GET", `/history/${runId}`);
