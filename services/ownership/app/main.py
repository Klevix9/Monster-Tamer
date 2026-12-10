"""Ownership service: the monsters each player owns, their teams and rewards."""

import logging
import re
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Path, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import db
from .auth import Player
from .errors import ApiError, install_error_handlers
from .monsters_client import MonstersClient, MonstersUnavailable
from .repository import (
    NewOwnedMonster,
    OwnedMonster,
    OwnershipRepository,
    PostgresOwnershipRepository,
    Team,
    init_schema,
)
from .rules import MAX_COLLECTION, MAX_TEAMS, Violation, check_team
from .starters import PARTNER_IV, StarterSource, ensure_starters, new_starter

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
TeamIdPath = Annotated[uuid.UUID, Path()]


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
    nickname: str | None = None


# US-13: the nickname is the only thing a player may change; IVs, species, gender are not
NICKNAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 '-]{0,19}")


class MonsterUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # any other attribute is refused (400)
    nickname: str | None = Field(max_length=40)  # null removes the nickname


class RewardIVs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hp: int = Field(ge=0, le=10)
    attack: int = Field(ge=0, le=10)
    defence: int = Field(ge=0, le=10)


class RewardInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID
    monster_id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    ivs: RewardIVs
    gender: Literal["male", "female"]


class StarterChoiceOut(BaseModel):
    chosen: str | None   # the monster_id chosen, None while the player can still choose
    options: list[str]   # the starter monsters to choose from


class StarterChoiceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monster_id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")


class TeamInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=30)
    members: list[uuid.UUID] = Field(max_length=10)


class TeamMemberOut(BaseModel):
    owned_id: uuid.UUID
    monster_id: str


class TeamOut(BaseModel):
    team_id: uuid.UUID
    name: str
    active: bool
    members: list[TeamMemberOut]
    created_at: datetime
    updated_at: datetime


class ViolationOut(BaseModel):
    rule: str
    message: str


class ValidationResult(BaseModel):
    valid: bool
    violations: list[ViolationOut]


class FighterOut(BaseModel):
    # a team member with what the encounter service needs to fight: IVs and gender
    owned_id: uuid.UUID
    monster_id: str
    ivs: IVs
    gender: Literal["male", "female"]


class TeamCheckOut(BaseModel):
    team_id: uuid.UUID
    player_id: uuid.UUID
    members: list[FighterOut]
    valid: bool
    violations: list[ViolationOut]


def _out(m: OwnedMonster) -> OwnedMonsterOut:
    return OwnedMonsterOut(
        owned_id=m.owned_id, monster_id=m.monster_id, source=m.source,
        obtained_at=m.obtained_at, gender=m.gender, nickname=m.nickname,
        ivs=IVs(hp=m.iv_hp, attack=m.iv_attack, defence=m.iv_defence),
    )


def _team_out(t: Team) -> TeamOut:
    return TeamOut(
        team_id=t.team_id, name=t.name, active=t.active,
        members=[TeamMemberOut(owned_id=m.owned_id, monster_id=m.monster_id) for m in t.members],
        created_at=t.created_at, updated_at=t.updated_at,
    )


def _result(violations: list[Violation]) -> ValidationResult:
    return ValidationResult(
        valid=not violations,
        violations=[ViolationOut(rule=v.rule, message=v.message) for v in violations],
    )


def _check(repo: OwnershipRepository, player_id: uuid.UUID, members: list[uuid.UUID]) -> list[Violation]:
    owned = repo.owned_ids(player_id, members) if members else set()
    return check_team(members, owned)


def _rule_error(violations: list[Violation]) -> JSONResponse:
    # 422: the team breaks the rules, nothing is saved
    return JSONResponse(status_code=422, content=_result(violations).model_dump())


def _my_team(repo: OwnershipRepository, team_id: uuid.UUID, player: uuid.UUID) -> Team:
    team = repo.get_team(team_id)
    if team is None:
        raise ApiError(404, "team_not_found", "This team does not exist.")
    if team.player_id != player:
        raise ApiError(403, "forbidden", "This team is not yours.")
    return team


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


def _starter_ids(monsters: StarterSource) -> list[str]:
    try:
        return monsters.starter_ids()
    except MonstersUnavailable as exc:
        log.warning("Could not get starters from Monsters: %s", exc)
        raise ApiError(503, "service_unavailable", "Please try again in a moment.") from exc


@app.get("/collection/starter", response_model=StarterChoiceOut)
def starter_choice(player: Player, repo: Repo, monsters: Monsters) -> StarterChoiceOut:
    """US-07: which starter the player may choose (once), and the one chosen."""
    _grant(repo, monsters, player)
    return StarterChoiceOut(chosen=repo.chosen_starter(player), options=_starter_ids(monsters))


@app.post("/collection/starter", response_model=OwnedMonsterOut, status_code=201)
def choose_starter(body: StarterChoiceInput, player: Player, repo: Repo, monsters: Monsters) -> OwnedMonsterOut:
    """US-07: one extra starter of the player's choice, with better IVs. Only once."""
    _grant(repo, monsters, player)
    if body.monster_id not in _starter_ids(monsters):
        raise ApiError(422, "not_a_starter", "You can only choose one of the starter monsters.")
    partner = new_starter(body.monster_id, PARTNER_IV)
    result = repo.choose_starter(player, partner, MAX_COLLECTION)
    if result == "already":
        raise ApiError(409, "starter_already_chosen", "You have already chosen your starter.")
    if result == "full":
        raise ApiError(409, "collection_full", f"The collection is full ({MAX_COLLECTION} monsters).")
    return next(_out(m) for m in repo.collection(player) if m.owned_id == partner.owned_id)


@app.patch("/collection/{owned_id}", response_model=OwnedMonsterOut)
def update_monster(owned_id: Annotated[uuid.UUID, Path()], body: MonsterUpdate, player: Player,
                   repo: Repo) -> OwnedMonsterOut:
    """US-13: give one of my monsters a nickname (or remove it with null)."""
    nickname = None if body.nickname is None else body.nickname.strip()
    if nickname is not None and not NICKNAME_RE.fullmatch(nickname):
        raise ApiError(422, "invalid_nickname",
                       "A nickname is 1-20 letters, digits, spaces, ' or -, starting with a letter or digit.")
    result = repo.rename(player, owned_id, nickname)
    if result == "missing":
        raise ApiError(404, "monster_not_found", "This monster does not exist.")
    if result == "forbidden":
        raise ApiError(403, "forbidden", "This monster is not yours.")
    return next(_out(m) for m in repo.collection(player) if m.owned_id == owned_id)


@app.get("/teams", response_model=list[TeamOut])
def list_teams(player: Player, repo: Repo) -> list[TeamOut]:
    return [_team_out(t) for t in repo.list_teams(player)]


@app.post("/teams", response_model=TeamOut, status_code=201)
def create_team(body: TeamInput, player: Player, repo: Repo) -> TeamOut | JSONResponse:
    violations = _check(repo, player, body.members)
    if violations:
        return _rule_error(violations)
    team = repo.create_team(player, body.name, body.members, MAX_TEAMS)
    if team is None:
        raise ApiError(409, "too_many_teams", f"You can save at most {MAX_TEAMS} teams.")
    return _team_out(team)


@app.post("/teams/validate", response_model=ValidationResult)
def validate_team(body: TeamInput, player: Player, repo: Repo) -> ValidationResult:
    # only checks the rules, nothing is saved
    return _result(_check(repo, player, body.members))


@app.get("/teams/{team_id}", response_model=TeamOut)
def get_team(team_id: TeamIdPath, player: Player, repo: Repo) -> TeamOut:
    return _team_out(_my_team(repo, team_id, player))


@app.put("/teams/{team_id}", response_model=TeamOut)
def update_team(team_id: TeamIdPath, body: TeamInput, player: Player, repo: Repo) -> TeamOut | JSONResponse:
    _my_team(repo, team_id, player)
    violations = _check(repo, player, body.members)
    if violations:
        return _rule_error(violations)
    return _team_out(repo.update_team(team_id, body.name, body.members))


@app.delete("/teams/{team_id}", status_code=204)
def delete_team(team_id: TeamIdPath, player: Player, repo: Repo) -> Response:
    _my_team(repo, team_id, player)
    repo.delete_team(team_id)
    return Response(status_code=204)


@app.post("/teams/{team_id}/activate", response_model=TeamOut)
def activate_team(team_id: TeamIdPath, player: Player, repo: Repo) -> TeamOut:
    _my_team(repo, team_id, player)
    return _team_out(repo.activate_team(team_id))


@app.get("/internal/players/{player_id}/teams/{team_id}", response_model=TeamCheckOut)
def internal_team_check(player_id: PlayerIdPath, team_id: TeamIdPath, repo: Repo) -> TeamCheckOut:
    # encounter calls this when a fight starts and keeps the answer
    # TODO: check a service token here
    return _team_check(repo, player_id, _my_team(repo, team_id, player_id))


@app.get("/internal/players/{player_id}/active-team", response_model=TeamCheckOut)
def internal_active_team(player_id: PlayerIdPath, repo: Repo) -> TeamCheckOut:
    # US-27: encounter fights a challenged friend's active team
    # TODO: check a service token here
    team = next((t for t in repo.list_teams(player_id) if t.active), None)
    if team is None:
        raise ApiError(404, "team_not_found", "This player has no active team.")
    return _team_check(repo, player_id, team)


def _team_check(repo: OwnershipRepository, player_id: uuid.UUID, team: Team) -> TeamCheckOut:
    members = [m.owned_id for m in team.members]
    result = _result(_check(repo, player_id, members))
    owned = {m.owned_id: m for m in repo.collection(player_id)}
    fighters = [
        FighterOut(owned_id=m.owned_id, monster_id=m.monster_id, gender=owned[m.owned_id].gender,
                   ivs=IVs(hp=owned[m.owned_id].iv_hp, attack=owned[m.owned_id].iv_attack,
                           defence=owned[m.owned_id].iv_defence))
        for m in team.members if m.owned_id in owned
    ]
    return TeamCheckOut(
        team_id=team.team_id, player_id=team.player_id,
        members=fighters, valid=result.valid, violations=result.violations,
    )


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
    # TODO: check a service token here
    granted_now = _grant(repo, monsters, player_id)
    response.status_code = 201 if granted_now else 200
    return [_out(m) for m in repo.collection(player_id) if m.source == "starter"]


@app.post(
    "/internal/players/{player_id}/rewards",
    response_model=OwnedMonsterOut,
    responses={201: {"description": "Monster added"}},
)
def internal_reward(
    player_id: PlayerIdPath, body: RewardInput, repo: Repo, monsters: Monsters, response: Response
) -> OwnedMonsterOut:
    # encounter calls this when a player wins
    # each run_id gives only one monster: 201 the first time, 200 after that
    # TODO: check a service token here
    existing = repo.reward_for_run(body.run_id)
    if existing is None:
        _grant(repo, monsters, player_id)
        if len(repo.collection(player_id)) >= MAX_COLLECTION:
            # US-12: a full collection gets no reward (the encounter result stays a success)
            raise ApiError(409, "collection_full", f"The collection is full ({MAX_COLLECTION} monsters).")
        try:
            known = monsters.monster_exists(body.monster_id)
        except MonstersUnavailable as exc:
            log.warning("Could not check the monster with Monsters: %s", exc)
            raise ApiError(503, "service_unavailable", "Please try again in a moment.") from exc
        if not known:
            raise ApiError(404, "monster_not_found", "This monster does not exist.")
        new = NewOwnedMonster(
            owned_id=uuid.uuid4(), monster_id=body.monster_id, source="encounter",
            iv_hp=body.ivs.hp, iv_attack=body.ivs.attack, iv_defence=body.ivs.defence,
            gender=body.gender,
        )
        owner, monster, created = repo.add_reward(player_id, body.run_id, new)
    else:
        owner, monster = existing
        created = False

    # the same run_id can't give a reward to someone else or a different monster
    if owner != player_id or monster.monster_id != body.monster_id:
        raise ApiError(409, "run_already_rewarded", "This run already gave a different reward.")

    response.status_code = 201 if created else 200
    return _out(monster)
