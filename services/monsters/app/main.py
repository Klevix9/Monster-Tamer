"""Monsters service: the list of all monsters in the game, with stats and images."""

import logging
import os
import re
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Response
from fastapi import Path as PathParam
from pydantic import BaseModel

from . import db
from .auth import Player
from .errors import ApiError, install_error_handlers
from .repository import Monster, MonsterRepository, PostgresMonsterRepository, init_and_seed
from .seed import MONSTER_ID_PATTERN, Element, Rarity, load_seed

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("monsters")

MAX_INTERNAL_IDS = 20


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # load the seed into the database at startup
    seed = load_seed(Path(os.environ.get("SEED_DIR", "/app/seed")))
    conn = db.connect_with_retry()
    try:
        init_and_seed(conn, seed)
    finally:
        conn.close()
    log.info("Seed loaded: %d monsters", len(seed))
    yield


app = FastAPI(title="Monster Tamers - monsters", version="0.3.0", lifespan=lifespan)
install_error_handlers(app)


# the tests replace this with a fake
def get_repo() -> Iterator[MonsterRepository]:
    conn = db.connect()
    try:
        yield PostgresMonsterRepository(conn)
    finally:
        conn.close()


Repo = Annotated[MonsterRepository, Depends(get_repo)]
MonsterId = Annotated[str, PathParam(pattern=MONSTER_ID_PATTERN)]


class Stats(BaseModel):
    hp: int
    attack: int
    defence: int
    speed: int


class MonsterSummary(BaseModel):
    id: str
    name: str
    image_url: str
    elements: list[Element]
    rarity: Rarity


class MonsterDetail(MonsterSummary):
    starter: bool
    stats: Stats


def _image_url(monster_id: str) -> str:
    return f"/monsters/{monster_id}/image"


def _summary(m: Monster) -> MonsterSummary:
    return MonsterSummary(
        id=m.id, name=m.name, image_url=_image_url(m.id), elements=m.elements, rarity=m.rarity
    )


def _detail(m: Monster) -> MonsterDetail:
    return MonsterDetail(
        id=m.id, name=m.name, image_url=_image_url(m.id), elements=m.elements,
        rarity=m.rarity, starter=m.is_starter,
        stats=Stats(hp=m.hp, attack=m.attack, defence=m.defence, speed=m.speed),
    )


def _not_found() -> ApiError:
    return ApiError(404, "monster_not_found", "This monster does not exist.")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# the next 3 need a login token (Player)

@app.get("/monsters", response_model=list[MonsterSummary])
def list_monsters(
    _player: Player,
    repo: Repo,
    element: Element | None = None,
    rarity: Rarity | None = None,
) -> list[MonsterSummary]:
    return [_summary(m) for m in repo.list_monsters(element, rarity)]


@app.get("/monsters/{monster_id}", response_model=MonsterDetail)
def get_monster(monster_id: MonsterId, _player: Player, repo: Repo) -> MonsterDetail:
    monster = repo.get(monster_id)
    if monster is None:
        raise _not_found()
    return _detail(monster)


@app.get(
    "/monsters/{monster_id}/image",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
def get_monster_image(monster_id: MonsterId, _player: Player, repo: Repo) -> Response:
    image = repo.get_image(monster_id)
    if image is None:
        raise _not_found()
    return Response(
        content=image,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


# internal: only for other services, the gateway blocks these from outside

@app.get("/internal/monsters", response_model=list[MonsterDetail])
def internal_get_monsters(
    repo: Repo,
    ids: Annotated[str, Query(min_length=1, max_length=1000)],
) -> list[MonsterDetail]:
    # several monsters in the order asked, the same id can be asked twice
    wanted = ids.split(",")
    if len(wanted) > MAX_INTERNAL_IDS:
        raise ApiError(400, "invalid_request", f"At most {MAX_INTERNAL_IDS} ids per call.")
    if any(not re.fullmatch(MONSTER_ID_PATTERN, i) for i in wanted):
        raise ApiError(400, "invalid_request", "Invalid monster id in 'ids'.")

    found = repo.get_many(sorted(set(wanted)))
    missing = sorted(set(wanted) - found.keys())
    if missing:
        raise ApiError(404, "monster_not_found", "Unknown monster ids: " + ", ".join(missing))
    return [_detail(found[i]) for i in wanted]


@app.get("/internal/starters", response_model=list[MonsterSummary])
def internal_starters(repo: Repo) -> list[MonsterSummary]:
    return [_summary(m) for m in repo.starters()]
