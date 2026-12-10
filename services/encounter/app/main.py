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
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from . import battle, db
from .auth import Player
from .catalogue import BY_ID, ENCOUNTERS, MAX_TEAM_SIZE, RUN_MINUTES, Encounter
from .clients import (
    HistorianApi, HttpHistorian, HttpMonsters, HttpOwnership, MonstersApi, OwnershipApi,
    Rejected, Unavailable,
)
from .errors import ApiError, install_error_handlers
from .repository import ACTIVE, PostgresRunRepository, Run, RunRepository, init_schema

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("encounter")

RETRY_EVERY_SECONDS = 5
RETRY_BATCH = 20


@dataclass
class Services:
    monsters: MonstersApi
    ownership: OwnershipApi
    historian: HistorianApi


# the tests replace these two with fakes
def get_repo() -> Iterator[RunRepository]:
    conn = db.connect()
    try:
        yield PostgresRunRepository(conn)
    finally:
        conn.close()


def get_services() -> Services:
    return Services(HttpMonsters(), HttpOwnership(), HttpHistorian())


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
    return battle.Fighter(details["id"], tuple(details["elements"]), stats["hp"], stats["attack"], stats["defence"])


@app.post("/encounters/{encounter_id}/runs", response_model=RunOut, status_code=201)
def start_run(encounter_id: EncounterIdPath, body: StartRunRequest, player: Player,
              repo: Repo, services: Svc) -> RunOut:
    """US-18: check the team with Ownership, copy it with its stats, start the run."""
    encounter = BY_ID.get(encounter_id)
    if encounter is None:
        raise ApiError(404, "encounter_not_found", "This encounter does not exist.")
    repo.expire_overdue(player)
    try:
        status, team = services.ownership.team(player, body.team_id)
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
        catalogue = services.monsters.details([m["monster_id"] for m in members] + [encounter.wild_monster_id])
    except Unavailable as exc:
        log.warning("Could not start a run: %s", exc)
        raise _unavailable() from exc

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
                      "defence": battle.final_stat(stats["defence"], ivs["defence"])},
        })
    wild = battle.scale_wild(_fighter(catalogue[encounter.wild_monster_id]), encounter.enemy_scale)
    wild_snapshot = {"monster_id": wild.monster_id, "elements": list(wild.elements), "enemy_scale": encounter.enemy_scale,
                     "stats": {"hp": wild.hp, "attack": wild.attack, "defence": wild.defence}}

    run = repo.create_run(uuid.uuid4(), player, encounter_id, snapshot, wild_snapshot, RUN_MINUTES)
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

    team = [battle.Fighter(m["monster_id"], tuple(m["elements"]), m["stats"]["hp"], m["stats"]["attack"],
                           m["stats"]["defence"]) for m in run.team]
    wild = run.wild
    wild_fighter = battle.Fighter(wild["monster_id"], tuple(wild["elements"]), wild["stats"]["hp"],
                                  wild["stats"]["attack"], wild["stats"]["defence"])
    seed = battle.new_seed()
    result = battle.simulate(team, wild_fighter, seed)
    outcome = {"seed": seed, "won": result.won, "rounds": result.rounds,
               "wild_hp_left": result.wild_hp_left, "team_defeated": result.team_defeated}
    reward = None
    if result.won:
        roll = battle.roll_reward(seed)
        reward = {"monster_id": BY_ID[run.encounter_id].reward_monster_id, "owned_id": None, "gender": roll.gender,
                  "ivs": {"hp": roll.iv_hp, "attack": roll.iv_attack, "defence": roll.iv_defence}}

    finished = repo.finish_run(run_id, "success" if result.won else "failure", outcome, reward)
    if finished is None:  # someone else resolved it first, or the time ran out meanwhile
        repo.expire_overdue(player)
        raise _ended_error(repo.get_run(run_id) or run)
    deliver(repo, services, finished)
    return _run_out(repo.get_run(run_id) or finished)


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
