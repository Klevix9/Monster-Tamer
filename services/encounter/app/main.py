"""Encounter service: lists encounters, starts runs with a team, resolves them.

The backend alone decides the outcome (docs/EncounterRules.md); the client never
sends a result. The result is saved first, in one atomic database update. The
reward (Ownership) and the history entry (Historian) are delivered afterwards and
retried until they succeed, so a crash or an outage never loses a finished run.
"""

import asyncio
import logging
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import battle, db
from .auth import Player
from .catalogue import BY_ID, ENCOUNTERS, MAX_TEAM_SIZE, MOVES, RUN_MINUTES, Encounter, moves_of
from .clients import (
    AccountApi,
    HistorianApi,
    HttpAccount,
    HttpHistorian,
    HttpMonsters,
    HttpOwnership,
    MonstersApi,
    OwnershipApi,
    Rejected,
    Unavailable,
)
from .errors import ApiError, install_error_handlers
from .repository import ACTIVE, Challenge, PostgresRunRepository, Run, RunRepository, init_schema

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("encounter")

RETRY_EVERY_SECONDS = 5
RETRY_BATCH = 20


@dataclass
class Services:
    monsters: MonstersApi
    ownership: OwnershipApi
    historian: HistorianApi
    account: AccountApi


# the tests replace these two with fakes
def get_repo() -> Iterator[RunRepository]:
    conn = db.connect()
    try:
        yield PostgresRunRepository(conn)
    finally:
        conn.close()


def get_services() -> Services:
    return Services(HttpMonsters(), HttpOwnership(), HttpHistorian(), HttpAccount())


Repo = Annotated[RunRepository, Depends(get_repo)]
Svc = Annotated[Services, Depends(get_services)]
RunIdPath = Annotated[uuid.UUID, Path()]
EncounterIdPath = Annotated[str, Path(pattern=r"^[a-z0-9-]{1,40}$")]


# ---------------------------------------------------------------------------
# Delivering the reward and the history entry (after the result is saved)
# ---------------------------------------------------------------------------
def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _history_entry(run: Run) -> dict:
    reward = run.reward if run.reward_state == "done" and run.reward else None
    return {
        "run_id": str(run.run_id),
        "player_id": str(run.player_id),
        "encounter_id": run.encounter_id,
        "encounter_name": BY_ID[run.encounter_id].name,
        "status": run.status,
        "team": run.team,
        "wild": run.wild,
        "outcome": run.outcome,
        "reward_monster_id": reward["monster_id"] if reward else None,
        "started_at": _iso(run.started_at),
        "ended_at": _iso(run.ended_at),
    }


def deliver(repo: RunRepository, services: Services, run: Run) -> None:
    """Best effort. Both calls are idempotent on run_id, so repeating them is safe."""
    if run.reward_state == "pending" and run.reward:
        try:
            given = services.ownership.reward(
                run.player_id, run.run_id, run.reward["monster_id"], run.reward["ivs"], run.reward["gender"])
            repo.mark_reward_done(run.run_id, uuid.UUID(str(given["owned_id"])))
        except Rejected as exc:
            log.error("Ownership refused the reward of run %s: %s", run.run_id, exc)
            repo.mark_reward_dropped(run.run_id)
        except (Unavailable, KeyError, ValueError) as exc:
            log.warning("Reward of run %s not delivered yet: %s", run.run_id, exc)
            return  # the history entry waits, so it can include the reward
        run = repo.get_run(run.run_id) or run
    if run.history_state == "pending":
        try:
            services.historian.record(_history_entry(run))
            repo.mark_history_done(run.run_id)
        except Rejected as exc:
            log.error("Historian refused the entry of run %s: %s", run.run_id, exc)
        except Unavailable as exc:
            log.warning("History of run %s not delivered yet: %s", run.run_id, exc)


def process_pending() -> None:
    """One round of the retry loop: expire overdue runs, then deliver what is pending."""
    conn = db.connect()
    try:
        repo = PostgresRunRepository(conn)
        repo.expire_overdue()
        services = get_services()
        for run in repo.pending(RETRY_BATCH):
            deliver(repo, services, run)
    finally:
        conn.close()


async def _retry_loop() -> None:
    while True:
        await asyncio.sleep(RETRY_EVERY_SECONDS)
        try:
            await asyncio.to_thread(process_pending)
        except Exception:  # keep the loop alive whatever happens
            log.exception("Retry round failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    conn = db.connect_with_retry()
    try:
        init_schema(conn)
    finally:
        conn.close()
    log.info("Database schema ready")
    task = asyncio.create_task(_retry_loop())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Monster Tamers - Encounter", version="0.2.0", lifespan=lifespan)
install_error_handlers(app)


# ---------------------------------------------------------------------------
# Bodies
# ---------------------------------------------------------------------------
class EncounterOut(BaseModel):
    encounter_id: str
    name: str
    description: str
    difficulty: str
    enemy_scale: float
    wild_monster_id: str
    reward_monster_id: str
    max_team_size: int
    available: bool


class StartRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team_id: uuid.UUID


class RewardOut(BaseModel):
    monster_id: str
    owned_id: uuid.UUID | None
    status: str  # pending (will be added, retried) or granted


class TurnRequest(BaseModel):
    """US-22: the only thing the player sends is the move. The server plays the turn."""
    model_config = ConfigDict(extra="forbid")
    move_id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")


class MoveOut(BaseModel):
    move_id: str
    name: str
    element: str | None
    power: int
    accuracy: int


class FighterHp(BaseModel):
    monster_id: str
    hp: int
    max_hp: int


class BattleOut(BaseModel):
    """The live battle. The seed is not here: it stays secret until the run has ended."""
    turn: int
    max_turns: int
    active: int                # index in team of the monster that is fighting
    team: list[FighterHp]
    wild: FighterHp
    moves: list[MoveOut]       # the moves the player can choose now (empty once the run has ended)
    last_turn: list[dict]      # what happened in the last turn, in order
    player_moves: list[str]    # every move the player chose so far


class RunOut(BaseModel):
    run_id: uuid.UUID
    encounter_id: str
    encounter_name: str
    status: str
    team: list[dict]
    wild: dict
    started_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    outcome: dict | None
    reward: RewardOut | None
    battle: BattleOut | None


def _encounter_out(e: Encounter) -> EncounterOut:
    return EncounterOut(
        encounter_id=e.encounter_id, name=e.name, description=e.description, difficulty=e.difficulty,
        enemy_scale=e.enemy_scale, wild_monster_id=e.wild_monster_id,
        reward_monster_id=e.reward_monster_id, max_team_size=MAX_TEAM_SIZE, available=True,
    )


def _run_out(run: Run) -> RunOut:
    reward = None
    if run.reward and run.reward_state in ("pending", "done"):
        owned = run.reward.get("owned_id")
        reward = RewardOut(
            monster_id=run.reward["monster_id"], owned_id=uuid.UUID(owned) if owned else None,
            status="granted" if run.reward_state == "done" else "pending")
    return RunOut(
        run_id=run.run_id, encounter_id=run.encounter_id, encounter_name=BY_ID[run.encounter_id].name,
        status=run.status, team=run.team, wild=run.wild, started_at=run.started_at,
        expires_at=run.expires_at, ended_at=run.ended_at, outcome=run.outcome, reward=reward,
        battle=_battle_out(run),
    )


# ---------------------------------------------------------------------------
# The battle of a run (US-22)
# ---------------------------------------------------------------------------
def _snapshot_fighter(m: dict) -> battle.Fighter:
    stats = m["stats"]
    return battle.Fighter(m["monster_id"], tuple(m["elements"]), stats["hp"], stats["attack"], stats["defence"],
                          stats.get("speed", 0), tuple(m.get("moves") or moves_of(m["monster_id"])))


def _fighters(run: Run) -> tuple[list[battle.Fighter], battle.Fighter]:
    return [_snapshot_fighter(m) for m in run.team], _snapshot_fighter(run.wild)


def _state(run: Run) -> battle.BattleState:
    """The saved battle, or a fresh one for a run started before turn-based battles."""
    if run.battle:
        return battle.BattleState.from_dict(run.battle)
    team, wild = _fighters(run)
    return battle.start(team, wild, battle.new_seed())


def _move_out(move_id: str) -> MoveOut:
    m = MOVES[move_id]
    return MoveOut(move_id=m.move_id, name=m.name, element=m.element, power=m.power, accuracy=m.accuracy)


def _battle_out(run: Run) -> BattleOut | None:
    if not run.battle and run.status != ACTIVE:
        return None  # an old run that ended before turn-based battles
    state = _state(run)
    team, wild = _fighters(run)
    return BattleOut(
        turn=state.turn, max_turns=battle.MAX_ROUNDS, active=state.active,
        team=[FighterHp(monster_id=f.monster_id, hp=hp, max_hp=f.hp * battle.HP_FACTOR)
              for f, hp in zip(team, state.team_hp, strict=True)],
        wild=FighterHp(monster_id=wild.monster_id, hp=state.wild_hp, max_hp=wild.hp * battle.HP_FACTOR),
        moves=[_move_out(m) for m in team[state.active].moves] if run.status == ACTIVE else [],
        last_turn=state.last_turn, player_moves=state.moves,
    )


def _my_run(repo: RunRepository, run_id: uuid.UUID, player: uuid.UUID) -> Run:
    repo.expire_overdue(player)  # a run past its 10 minutes counts as expired
    run = repo.get_run(run_id)
    if run is None:
        raise ApiError(404, "run_not_found", "This encounter run does not exist.")
    if run.player_id != player:
        raise ApiError(403, "forbidden", "This encounter is not yours.")
    return run


def _unavailable() -> ApiError:
    return ApiError(503, "service_unavailable", "Please try again in a moment.")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/encounters", response_model=list[EncounterOut])
def list_encounters(_player: Player) -> list[EncounterOut]:
    return [_encounter_out(e) for e in ENCOUNTERS]


@app.get("/encounters/{encounter_id}", response_model=EncounterOut)
def get_encounter(encounter_id: EncounterIdPath, _player: Player) -> EncounterOut:
    encounter = BY_ID.get(encounter_id)
    if encounter is None:
        raise ApiError(404, "encounter_not_found", "This encounter does not exist.")
    return _encounter_out(encounter)


def _fighter(details: dict) -> battle.Fighter:
    stats = details["stats"]
    return battle.Fighter(details["id"], tuple(details["elements"]), stats["hp"], stats["attack"], stats["defence"],
                          stats.get("speed", 0), tuple(moves_of(details["id"])))


def _team_members(status: int, team: dict | None) -> list[dict]:
    """The members of a team Ownership checked, or the error the player sees."""
    if status == 404:
        raise ApiError(404, "team_not_found", "This team does not exist.")
    if status == 403:
        raise ApiError(403, "forbidden", "This team is not yours.")
    if team is None:
        raise Unavailable("ownership sent no team")
    if not team.get("valid") or not team.get("members"):
        problems = " ".join(v.get("message", "") for v in team.get("violations", []))
        raise ApiError(422, "invalid_team", problems or "This team is not valid.")
    members = team["members"]
    if len(members) > MAX_TEAM_SIZE:
        raise ApiError(422, "invalid_team", f"A team has 1 to {MAX_TEAM_SIZE} monsters.")
    return members


def _snapshot(members: list[dict], catalogue: dict) -> list[dict]:
    """A copy of the team with its final stats, so later changes do not change this battle."""
    snapshot = []
    for m in members:
        species = catalogue[m["monster_id"]]
        stats = species["stats"]
        ivs = m["ivs"]
        snapshot.append({
            "owned_id": m["owned_id"], "monster_id": m["monster_id"], "elements": species["elements"],
            "ivs": ivs,
            "stats": {"hp": battle.final_stat(stats["hp"], ivs["hp"]),
                      "attack": battle.final_stat(stats["attack"], ivs["attack"]),
                      "defence": battle.final_stat(stats["defence"], ivs["defence"]),
                      "speed": stats.get("speed", 0)},
            "moves": moves_of(m["monster_id"]),
        })
    return snapshot


@app.post("/encounters/{encounter_id}/runs", response_model=RunOut, status_code=201)
def start_run(encounter_id: EncounterIdPath, body: StartRunRequest, player: Player,
              repo: Repo, services: Svc) -> RunOut:
    """US-18: check the team with Ownership, copy it with its stats, start the run."""
    encounter = BY_ID.get(encounter_id)
    if encounter is None:
        raise ApiError(404, "encounter_not_found", "This encounter does not exist.")
    repo.expire_overdue(player)
    try:
        members = _team_members(*services.ownership.team(player, body.team_id))
        catalogue = services.monsters.details([m["monster_id"] for m in members] + [encounter.wild_monster_id])
    except Unavailable as exc:
        log.warning("Could not start a run: %s", exc)
        raise _unavailable() from exc

    snapshot = _snapshot(members, catalogue)
    wild = battle.scale_wild(_fighter(catalogue[encounter.wild_monster_id]), encounter.enemy_scale)
    wild_snapshot = {"monster_id": wild.monster_id, "elements": list(wild.elements),
                     "enemy_scale": encounter.enemy_scale,
                     "stats": {"hp": wild.hp, "attack": wild.attack, "defence": wild.defence, "speed": wild.speed},
                     "moves": list(wild.moves)}
    state = battle.start([_snapshot_fighter(m) for m in snapshot], wild, battle.new_seed())

    run = repo.create_run(uuid.uuid4(), player, encounter_id, snapshot, wild_snapshot, RUN_MINUTES, state.to_dict())
    if run is None:
        raise ApiError(409, "run_in_progress", "Finish your current encounter first.")
    return _run_out(run)


@app.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: RunIdPath, player: Player, repo: Repo, services: Svc) -> RunOut:
    """US-20. Also gives a delivery that was still pending another try."""
    run = _my_run(repo, run_id, player)
    if run.status != ACTIVE and (run.reward_state == "pending" or run.history_state == "pending"):
        deliver(repo, services, run)
        run = repo.get_run(run_id) or run
    return _run_out(run)


def _ended_error(run: Run) -> ApiError:
    if run.status == "expired":
        return ApiError(409, "run_expired", "Time is up, this encounter has ended.")
    return ApiError(409, "run_already_ended", "This encounter is already over.")


@app.post("/runs/{run_id}/resolve", response_model=RunOut)
async def resolve_run(run_id: RunIdPath, request: Request, player: Player, repo: Repo, services: Svc) -> RunOut:
    """US-19: the server plays the battle. The request must have no body."""
    has_body = bool(await request.body())
    # DB and service calls block: keep them off the event loop like the sync endpoints
    return await run_in_threadpool(_resolve_run, run_id, has_body, player, repo, services)


def _resolve_run(run_id: uuid.UUID, has_body: bool, player, repo: RunRepository, services) -> RunOut:
    run = _my_run(repo, run_id, player)
    if has_body:
        raise ApiError(400, "body_not_allowed", "The result is decided by the server.")
    if run.status != ACTIVE:
        raise _ended_error(run)

    team, wild = _fighters(run)
    before = _state(run)
    state, won = battle.auto_play(team, wild, before)  # plays the remaining turns, auto-picking moves
    return _finish(repo, services, run, before.turn, state, won, player)


def _conflict(repo: RunRepository, run: Run, player: uuid.UUID) -> ApiError:
    """The save did not happen: the run ended meanwhile, or another request played this turn."""
    repo.expire_overdue(player)
    now = repo.get_run(run.run_id) or run
    if now.status != ACTIVE:
        return _ended_error(now)
    return ApiError(409, "turn_conflict", "This turn was already played. Reload the battle.")


def _finish(repo: RunRepository, services: Services, run: Run, expected_turn: int,
            state: battle.BattleState, won: bool, player: uuid.UUID) -> RunOut:
    """Saves the result in one atomic update, then delivers reward and history (retried if needed)."""
    outcome = {"seed": state.seed, "won": won, "rounds": state.turn, "wild_hp_left": state.wild_hp,
               "team_defeated": len(state.fainted_in), "moves": state.moves}
    reward = None
    if won:
        roll = battle.roll_reward(state.seed)
        reward = {"monster_id": BY_ID[run.encounter_id].reward_monster_id, "owned_id": None, "gender": roll.gender,
                  "ivs": {"hp": roll.iv_hp, "attack": roll.iv_attack, "defence": roll.iv_defence}}
    finished = repo.finish_run(run.run_id, "success" if won else "failure", outcome, reward,
                               state.to_dict(), expected_turn)
    if finished is None:
        raise _conflict(repo, run, player)
    deliver(repo, services, finished)
    return _run_out(repo.get_run(run.run_id) or finished)


@app.post("/runs/{run_id}/turns", response_model=RunOut)
def take_turn(run_id: RunIdPath, body: TurnRequest, player: Player, repo: Repo, services: Svc) -> RunOut:
    """US-22: the player picks a move for the active monster; the server plays the whole turn."""
    run = _my_run(repo, run_id, player)
    if run.status != ACTIVE:
        raise _ended_error(run)
    team, wild = _fighters(run)
    before = _state(run)
    fighter = team[before.active]
    if body.move_id not in fighter.moves:
        raise ApiError(422, "move_not_allowed", "Your active monster does not know this move.")
    state, result = battle.play_turn(team, wild, before, body.move_id)
    if result:
        return _finish(repo, services, run, before.turn, state, result == "won", player)
    saved = repo.save_turn(run.run_id, before.turn, state.to_dict(), RUN_MINUTES)
    if saved is None:
        raise _conflict(repo, run, player)
    return _run_out(saved)


@app.post("/runs/{run_id}/abandon", response_model=RunOut)
def abandon_run(run_id: RunIdPath, player: Player, repo: Repo, services: Svc) -> RunOut:
    """US-21 (optional): leave the encounter, recorded as a failure, no reward."""
    run = _my_run(repo, run_id, player)
    if run.status != ACTIVE:
        raise _ended_error(run)
    finished = repo.finish_run(run_id, "abandoned", None, None)
    if finished is None:
        repo.expire_overdue(player)
        raise _ended_error(repo.get_run(run_id) or run)
    deliver(repo, services, finished)
    return _run_out(repo.get_run(run_id) or finished)


# ---------------------------------------------------------------------------
# US-27: challenge a friend. The friend's active team defends; the battle is played at once.
# ---------------------------------------------------------------------------
CHALLENGE_LIST_LIMIT = 20


class ChallengeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opponent_id: uuid.UUID
    team_id: uuid.UUID


class ChallengeOut(BaseModel):
    challenge_id: uuid.UUID
    challenger_id: uuid.UUID
    opponent_id: uuid.UUID
    result: str            # from the point of view of the player who asks: won, lost or draw
    winner: str            # challenger, opponent or draw
    rounds: int
    seed: str
    challenger_team: list[dict]
    opponent_team: list[dict]
    created_at: datetime


def _challenge_out(c: Challenge, viewer: uuid.UUID) -> ChallengeOut:
    mine = battle.CHALLENGER if viewer == c.challenger_id else battle.OPPONENT
    result = "draw" if c.winner == "draw" else ("won" if c.winner == mine else "lost")
    return ChallengeOut(
        challenge_id=c.challenge_id, challenger_id=c.challenger_id, opponent_id=c.opponent_id, result=result,
        winner=c.winner, rounds=c.rounds, seed=c.seed, challenger_team=c.challenger_team,
        opponent_team=c.opponent_team, created_at=c.created_at,
    )


@app.post("/challenges", response_model=ChallengeOut, status_code=201)
def create_challenge(body: ChallengeRequest, player: Player, repo: Repo, services: Svc) -> ChallengeOut:
    if body.opponent_id == player:
        raise ApiError(422, "cannot_challenge_yourself", "Pick a friend to challenge.")
    try:
        if not services.account.are_friends(player, body.opponent_id):
            raise ApiError(403, "not_friends", "You can only challenge your friends.")
        mine = _team_members(*services.ownership.team(player, body.team_id))
        status, their_team = services.ownership.active_team(body.opponent_id)
        if status == 404:
            raise ApiError(409, "opponent_has_no_team", "Your friend has no team ready yet.")
        try:
            theirs = _team_members(status, their_team)
        except ApiError as exc:  # their team is no longer valid: it is their problem, not the request's
            raise ApiError(409, "opponent_has_no_team", "Your friend has no valid team right now.") from exc
        catalogue = services.monsters.details(sorted({m["monster_id"] for m in mine + theirs}))
    except Unavailable as exc:
        log.warning("Could not start a challenge: %s", exc)
        raise _unavailable() from exc

    mine_snap, theirs_snap = _snapshot(mine, catalogue), _snapshot(theirs, catalogue)
    seed = battle.new_seed()
    result = battle.duel([_snapshot_fighter(m) for m in mine_snap], [_snapshot_fighter(m) for m in theirs_snap], seed)
    challenge = Challenge(uuid.uuid4(), player, body.opponent_id, mine_snap, theirs_snap, seed, result.winner,
                          result.rounds, datetime.now(UTC))
    repo.create_challenge(challenge)
    return _challenge_out(challenge, player)


@app.get("/challenges", response_model=list[ChallengeOut])
def list_challenges(player: Player, repo: Repo) -> list[ChallengeOut]:
    """The latest challenges the player sent or received, newest first."""
    return [_challenge_out(c, player) for c in repo.challenges_of(player, CHALLENGE_LIST_LIMIT)]


@app.get("/challenges/{challenge_id}", response_model=ChallengeOut)
def get_challenge(challenge_id: Annotated[uuid.UUID, Path()], player: Player, repo: Repo) -> ChallengeOut:
    c = repo.get_challenge(challenge_id)
    if c is None:
        raise ApiError(404, "challenge_not_found", "This challenge does not exist.")
    if player not in (c.challenger_id, c.opponent_id):
        raise ApiError(403, "forbidden", "You did not take part in this challenge.")
    return _challenge_out(c, player)
