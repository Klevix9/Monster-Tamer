"""Ownership service: the monsters each player owns."""

import logging
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Path, Response
from pydantic import BaseModel

from . import db
from .auth import Player
from .errors import ApiError, install_error_handlers
from .monsters_client import MonstersClient, MonstersUnavailable
from .repository import OwnedMonster, OwnershipRepository, PostgresOwnershipRepository, init_schema
from .starters import StarterSource, ensure_starters

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ownership")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # create the tables at startup if they don't exist
    conn = db.connect_with_retry()
    try:
        init_schema(conn)
    finally:
        conn.close()
    log.info("Database schema ready")
    yield


app = FastAPI(title="Monster Tamers - Ownership", version="0.2.0", lifespan=lifespan)
install_error_handlers(app)


# the tests replace these two with fakes
def get_repo() -> Iterator[OwnershipRepository]:
    conn = db.connect()
    try:
        yield PostgresOwnershipRepository(conn)
    finally:
        conn.close()


def get_monsters() -> StarterSource:
    return MonstersClient()


Repo = Annotated[OwnershipRepository, Depends(get_repo)]
Monsters = Annotated[StarterSource, Depends(get_monsters)]
PlayerIdPath = Annotated[uuid.UUID, Path()]


class IVs(BaseModel):
    hp: int
    attack: int
    defence: int


class OwnedMonsterOut(BaseModel):
    owned_id: uuid.UUID
    monster_id: str
    source: Literal["starter", "encounter"]
    obtained_at: datetime
    ivs: IVs
    gender: Literal["male", "female"]


def _out(m: OwnedMonster) -> OwnedMonsterOut:
    return OwnedMonsterOut(
        owned_id=m.owned_id, monster_id=m.monster_id, source=m.source,
        obtained_at=m.obtained_at, gender=m.gender,
        ivs=IVs(hp=m.iv_hp, attack=m.iv_attack, defence=m.iv_defence),
    )


def _grant(repo: OwnershipRepository, monsters: StarterSource, player_id: uuid.UUID) -> bool:
    try:
        return ensure_starters(repo, monsters, player_id)
    except MonstersUnavailable as exc:
        # nothing was saved, so the player can just try again
        log.warning("Could not get starters from Monsters: %s", exc)
        raise ApiError(503, "service_unavailable", "Please try again in a moment.") from exc


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/collection", response_model=list[OwnedMonsterOut])
def get_collection(player: Player, repo: Repo, monsters: Monsters) -> list[OwnedMonsterOut]:
    # first visit: give the starters, then return the collection
    _grant(repo, monsters, player)
    return [_out(m) for m in repo.collection(player)]


@app.post(
    "/internal/players/{player_id}/starters",
    response_model=list[OwnedMonsterOut],
    responses={201: {"description": "Starters granted now"}},
)
def internal_grant_starters(
    player_id: PlayerIdPath, repo: Repo, monsters: Monsters, response: Response
) -> list[OwnedMonsterOut]:
    # account can call this after registration (optional)
    # 201 the first time, 200 after that
    # TODO (#39): check a service token here
    granted_now = _grant(repo, monsters, player_id)
    response.status_code = 201 if granted_now else 200
    return [_out(m) for m in repo.collection(player_id) if m.source == "starter"]
