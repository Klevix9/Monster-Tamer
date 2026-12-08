"""Historian service: the record of every finished encounter run.

Only Encounter writes (POST /internal/history, which the gateway blocks from outside).
Players can only read their own entries. An entry can never be changed once recorded.
"""

import logging
from datetime import timezone
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Path, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from . import db
from .auth import Player
from .errors import ApiError, install_error_handlers
from .repository import HistoryRepository, PostgresHistoryRepository, init_schema

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("historian")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    conn = db.connect_with_retry()
    try:
        init_schema(conn)
    finally:
        conn.close()
    log.info("Database schema ready")
    yield


app = FastAPI(title="Monster Tamers - Historian", version="0.2.0", lifespan=lifespan)
install_error_handlers(app)


# the tests replace this with a fake
def get_repo() -> Iterator[HistoryRepository]:
    conn = db.connect()
    try:
        yield PostgresHistoryRepository(conn)
    finally:
        conn.close()


Repo = Annotated[HistoryRepository, Depends(get_repo)]
MONSTER_ID = r"^[a-z0-9-]{1,40}$"
MoveId = Annotated[str, Field(pattern=MONSTER_ID)]


class Stats(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hp: int = Field(ge=0, le=100_000)
    attack: int = Field(ge=0, le=100_000)
    defence: int = Field(ge=0, le=100_000)
    speed: int | None = Field(default=None, ge=0, le=100_000, exclude_if=lambda v: v is None)  # none before US-22


class IVs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hp: int = Field(ge=0, le=10)
    attack: int = Field(ge=0, le=10)
    defence: int = Field(ge=0, le=10)


class SnapshotMember(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owned_id: uuid.UUID
    monster_id: str = Field(pattern=MONSTER_ID)
    elements: list[str] = Field(max_length=2)
    ivs: IVs
    stats: Stats
    moves: list[MoveId] | None = Field(default=None, max_length=4, exclude_if=lambda v: v is None)


class WildSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monster_id: str = Field(pattern=MONSTER_ID)
    elements: list[str] = Field(max_length=2)
    enemy_scale: float
    stats: Stats
    moves: list[MoveId] | None = Field(default=None, max_length=4, exclude_if=lambda v: v is None)


class Outcome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: str = Field(pattern=r"^[a-z0-9]{16}$")
    won: bool
    rounds: int = Field(ge=1, le=50)
    wild_hp_left: int = Field(ge=0)
    team_defeated: int = Field(ge=0, le=10)
    moves: list[MoveId] = Field(default_factory=list, max_length=50)  # US-22: the moves the player chose


class HistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID
    player_id: uuid.UUID
    encounter_id: str = Field(pattern=MONSTER_ID)
    encounter_name: str = Field(min_length=1, max_length=60)
    status: Literal["success", "failure", "expired", "abandoned"]
    team: list[SnapshotMember] = Field(min_length=1, max_length=10)
    wild: WildSnapshot
    outcome: Outcome | None = None  # none for expired and abandoned runs
    reward_monster_id: str | None = Field(default=None, pattern=MONSTER_ID)
    started_at: AwareDatetime
    ended_at: AwareDatetime


class HistorySummary(BaseModel):
    run_id: uuid.UUID
    encounter_id: str
    encounter_name: str
    status: str
    ended_at: AwareDatetime
    reward_monster_id: str | None


def _normal(entry: HistoryEntry) -> dict:
    """The entry as stored. Same data always gives the same dict, whatever the time zone written."""
    data = entry.model_dump(mode="json")
    for key in ("started_at", "ended_at"):
        data[key] = getattr(entry, key).astimezone(tz=timezone.utc).isoformat()
    return data


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/history", response_model=list[HistorySummary])
def list_history(
    player: Player, repo: Repo,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> list[HistorySummary]:
    """US-23: only this player's entries, newest first."""
    return [HistorySummary(**{k: e[k] for k in HistorySummary.model_fields}) for e in
            repo.list_for(player, limit, offset)]


@app.get("/history/{run_id}", response_model=HistoryEntry)
def get_history(run_id: Annotated[uuid.UUID, Path()], player: Player, repo: Repo) -> HistoryEntry:
    """US-24: the details of one run, with the team as it was."""
    entry = repo.get(run_id)
    if entry is None:
        raise ApiError(404, "not_found", "This encounter does not exist.")
    if uuid.UUID(entry["player_id"]) != player:
        raise ApiError(403, "forbidden", "This encounter is not yours.")
    return HistoryEntry(**entry)


@app.post("/internal/history", response_model=HistoryEntry, responses={201: {"description": "Recorded"}})
def record_history(body: HistoryEntry, repo: Repo, response: Response) -> HistoryEntry:
    """Called by Encounter when a run ends. Idempotent on run_id.

    TODO: check a service token here (today only the gateway blocking /internal protects it).
    """
    result = repo.record(_normal(body))
    if result == "conflict":
        raise ApiError(409, "conflict", "A different result is already recorded for this run.")
    response.status_code = 201 if result == "created" else 200
    return body
