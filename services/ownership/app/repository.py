"""Database tables and queries for the ownership service."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class NewOwnedMonster:
    owned_id: uuid.UUID
    monster_id: str
    source: str  # "starter" or "encounter"
    iv_hp: int
    iv_attack: int
    iv_defence: int
    gender: str  # "male" or "female"


@dataclass(frozen=True)
class OwnedMonster(NewOwnedMonster):
    obtained_at: datetime
    nickname: str | None = None  # US-13


@dataclass(frozen=True)
class TeamMember:
    owned_id: uuid.UUID
    monster_id: str


@dataclass(frozen=True)
class Team:
    team_id: uuid.UUID
    player_id: uuid.UUID
    name: str
    active: bool
    members: tuple[TeamMember, ...]
    created_at: datetime
    updated_at: datetime


class OwnershipRepository(Protocol):
    def has_player(self, player_id: uuid.UUID) -> bool: ...
    def grant_starters(self, player_id: uuid.UUID, starters: list[NewOwnedMonster]) -> bool: ...
    def collection(self, player_id: uuid.UUID) -> list[OwnedMonster]: ...
    def owned_ids(self, player_id: uuid.UUID, owned_ids: list[uuid.UUID]) -> set[uuid.UUID]: ...
    def list_teams(self, player_id: uuid.UUID) -> list[Team]: ...
    def get_team(self, team_id: uuid.UUID) -> Team | None: ...
    def create_team(self, player_id: uuid.UUID, name: str, members: list[uuid.UUID],
                    max_teams: int) -> Team | None: ...
    def update_team(self, team_id: uuid.UUID, name: str, members: list[uuid.UUID]) -> Team: ...
    def delete_team(self, team_id: uuid.UUID) -> None: ...
    def activate_team(self, team_id: uuid.UUID) -> Team: ...
    def reward_for_run(self, run_id: uuid.UUID) -> tuple[uuid.UUID, OwnedMonster] | None: ...
    def add_reward(self, player_id: uuid.UUID, run_id: uuid.UUID,
                   monster: NewOwnedMonster) -> tuple[uuid.UUID, OwnedMonster, bool]: ...
    def rename(self, player_id: uuid.UUID, owned_id: uuid.UUID, nickname: str | None) -> str:
        """US-13: "ok", "missing" (no such monster) or "forbidden" (someone else's). Changes only on "ok"."""
    def chosen_starter(self, player_id: uuid.UUID) -> str | None: ...
    def choose_starter(self, player_id: uuid.UUID, monster: NewOwnedMonster, max_collection: int) -> str:
        """US-07: "ok", "already" (a starter was chosen before) or "full". Adds the monster only on "ok"."""


# one row per player who got the starters, so they are only given once
SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS players (
        player_id            UUID PRIMARY KEY,
        starters_granted_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS owned_monsters (
        owned_id     UUID PRIMARY KEY,
        player_id    UUID NOT NULL REFERENCES players (player_id),
        monster_id   TEXT NOT NULL,
        source       TEXT NOT NULL CHECK (source IN ('starter', 'encounter')),
        iv_hp        SMALLINT NOT NULL CHECK (iv_hp BETWEEN 0 AND 10),
        iv_attack    SMALLINT NOT NULL CHECK (iv_attack BETWEEN 0 AND 10),
        iv_defence   SMALLINT NOT NULL CHECK (iv_defence BETWEEN 0 AND 10),
        gender       TEXT NOT NULL CHECK (gender IN ('male', 'female')),
        obtained_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS owned_monsters_by_player
        ON owned_monsters (player_id, obtained_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS teams (
        team_id     UUID PRIMARY KEY,
        player_id   UUID NOT NULL REFERENCES players (player_id),
        name        TEXT NOT NULL,
        active      BOOLEAN NOT NULL DEFAULT false,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS team_members (
        team_id   UUID NOT NULL REFERENCES teams (team_id) ON DELETE CASCADE,
        position  SMALLINT NOT NULL,
        owned_id  UUID NOT NULL REFERENCES owned_monsters (owned_id),
        PRIMARY KEY (team_id, position),
        UNIQUE (team_id, owned_id)
    )
    """,
    # rewards: each encounter run can give only one monster
    """
    ALTER TABLE owned_monsters ADD COLUMN IF NOT EXISTS run_id UUID
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS owned_monsters_one_per_run
        ON owned_monsters (run_id)
    """,
    # at most one active team per player
    """
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_team_per_player
        ON teams (player_id) WHERE active
    """,
    # US-07: the starter the player chose (once), on top of the three US-06 starters
    """
    ALTER TABLE players ADD COLUMN IF NOT EXISTS starter_choice TEXT
    """,
    # US-13: the one attribute a player may change
    """
    ALTER TABLE owned_monsters ADD COLUMN IF NOT EXISTS nickname TEXT
    """,
]

INSERT_OWNED = """
INSERT INTO owned_monsters
    (owned_id, player_id, monster_id, source, iv_hp, iv_attack, iv_defence, gender)
VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s)
"""


def init_schema(conn) -> None:
    cur = conn.cursor()
    try:
        for statement in SCHEMA:
            cur.execute(statement)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


class PostgresOwnershipRepository:
    def __init__(self, conn) -> None:
        self._conn = conn

    def has_player(self, player_id: uuid.UUID) -> bool:
        cur = self._conn.cursor()
        try:
            cur.execute("SELECT 1 FROM players WHERE player_id = %s::uuid", (str(player_id),))
            return bool(cur.fetchall())
        finally:
            cur.close()
            self._conn.commit()

    def grant_starters(self, player_id: uuid.UUID, starters: list[NewOwnedMonster]) -> bool:
        # all in one transaction. if the player row already exists,
        # nothing is added (also when two requests come at the same time)
        cur = self._conn.cursor()
        try:
            cur.execute(
                "INSERT INTO players (player_id) VALUES (%s::uuid) "
                "ON CONFLICT (player_id) DO NOTHING RETURNING player_id",
                (str(player_id),),
            )
            if not cur.fetchall():
                self._conn.rollback()
                return False
            for m in starters:
                cur.execute(
                    INSERT_OWNED,
                    (str(m.owned_id), str(player_id), m.monster_id, m.source,
                     m.iv_hp, m.iv_attack, m.iv_defence, m.gender),
                )
            self._conn.commit()
            return True
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def collection(self, player_id: uuid.UUID) -> list[OwnedMonster]:
        cur = self._conn.cursor()
        try:
            cur.execute(
                "SELECT owned_id, monster_id, source, iv_hp, iv_attack, iv_defence, gender, "
                "obtained_at, nickname FROM owned_monsters WHERE player_id = %s::uuid "
                "ORDER BY obtained_at, monster_id, owned_id",
                (str(player_id),),
            )
            rows = cur.fetchall()
        finally:
            cur.close()
            self._conn.commit()
        return [
            OwnedMonster(
                owned_id=uuid.UUID(str(r[0])), monster_id=r[1], source=r[2], iv_hp=r[3],
                iv_attack=r[4], iv_defence=r[5], gender=r[6], obtained_at=r[7], nickname=r[8],
            )
            for r in rows
        ]

    def owned_ids(self, player_id: uuid.UUID, owned_ids: list[uuid.UUID]) -> set[uuid.UUID]:
        # which of these monsters belong to this player
        cur = self._conn.cursor()
        try:
            cur.execute(
                "SELECT owned_id FROM owned_monsters "
                "WHERE player_id = %s::uuid AND owned_id = ANY(%s::uuid[])",
                (str(player_id), [str(i) for i in owned_ids]),
            )
            rows = cur.fetchall()
        finally:
            cur.close()
            self._conn.commit()
        return {uuid.UUID(str(r[0])) for r in rows}

    def _members(self, cur, team_ids: list[str]) -> dict[str, list[TeamMember]]:
        if not team_ids:
            return {}
        cur.execute(
            "SELECT tm.team_id, tm.owned_id, om.monster_id FROM team_members tm "
            "JOIN owned_monsters om ON om.owned_id = tm.owned_id "
            "WHERE tm.team_id = ANY(%s::uuid[]) ORDER BY tm.team_id, tm.position",
            (team_ids,),
        )
        members: dict[str, list[TeamMember]] = {}
        for team_id, owned_id, monster_id in cur.fetchall():
            members.setdefault(str(team_id), []).append(
                TeamMember(owned_id=uuid.UUID(str(owned_id)), monster_id=monster_id)
            )
        return members

    def _to_teams(self, cur, rows) -> list[Team]:
        members = self._members(cur, [str(r[0]) for r in rows])
        return [
            Team(
                team_id=uuid.UUID(str(r[0])), player_id=uuid.UUID(str(r[1])), name=r[2],
                active=r[3], members=tuple(members.get(str(r[0]), [])),
                created_at=r[4], updated_at=r[5],
            )
            for r in rows
        ]

    def list_teams(self, player_id: uuid.UUID) -> list[Team]:
        cur = self._conn.cursor()
        try:
            cur.execute(
                "SELECT team_id, player_id, name, active, created_at, updated_at FROM teams "
                "WHERE player_id = %s::uuid ORDER BY created_at, team_id",
                (str(player_id),),
            )
            return self._to_teams(cur, cur.fetchall())
        finally:
            cur.close()
            self._conn.commit()

    def get_team(self, team_id: uuid.UUID) -> Team | None:
        cur = self._conn.cursor()
        try:
            cur.execute(
                "SELECT team_id, player_id, name, active, created_at, updated_at FROM teams "
                "WHERE team_id = %s::uuid",
                (str(team_id),),
            )
            teams = self._to_teams(cur, cur.fetchall())
            return teams[0] if teams else None
        finally:
            cur.close()
            self._conn.commit()

    def _insert_members(self, cur, team_id: uuid.UUID, members: list[uuid.UUID]) -> None:
        for position, owned_id in enumerate(members):
            cur.execute(
                "INSERT INTO team_members (team_id, position, owned_id) "
                "VALUES (%s::uuid, %s, %s::uuid)",
                (str(team_id), position, str(owned_id)),
            )

    def create_team(self, player_id: uuid.UUID, name: str, members: list[uuid.UUID],
                    max_teams: int) -> Team | None:
        # returns None if the player already has max_teams teams
        team_id = uuid.uuid4()
        cur = self._conn.cursor()
        try:
            # lock the player so two requests can't both create the last team
            cur.execute("SELECT 1 FROM players WHERE player_id = %s::uuid FOR UPDATE",
                        (str(player_id),))
            cur.execute("SELECT count(*) FROM teams WHERE player_id = %s::uuid", (str(player_id),))
            count = cur.fetchall()[0][0]
            if count >= max_teams:
                self._conn.rollback()
                return None
            # the first team is the active one
            cur.execute(
                "INSERT INTO teams (team_id, player_id, name, active) "
                "VALUES (%s::uuid, %s::uuid, %s, %s)",
                (str(team_id), str(player_id), name, count == 0),
            )
            self._insert_members(cur, team_id, members)
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()
        return self.get_team(team_id)

    def update_team(self, team_id: uuid.UUID, name: str, members: list[uuid.UUID]) -> Team:
        cur = self._conn.cursor()
        try:
            cur.execute("DELETE FROM team_members WHERE team_id = %s::uuid", (str(team_id),))
            self._insert_members(cur, team_id, members)
            cur.execute(
                "UPDATE teams SET name = %s, updated_at = now() WHERE team_id = %s::uuid",
                (name, str(team_id)),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()
        return self.get_team(team_id)

    def delete_team(self, team_id: uuid.UUID) -> None:
        cur = self._conn.cursor()
        try:
            cur.execute(
                "DELETE FROM teams WHERE team_id = %s::uuid RETURNING player_id, active",
                (str(team_id),),
            )
            rows = cur.fetchall()
            # if the active team was deleted, the oldest other team becomes active
            if rows and rows[0][1]:
                cur.execute(
                    "UPDATE teams SET active = true WHERE team_id = ("
                    "SELECT team_id FROM teams WHERE player_id = %s::uuid "
                    "ORDER BY created_at, team_id LIMIT 1)",
                    (str(rows[0][0]),),
                )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def activate_team(self, team_id: uuid.UUID) -> Team:
        cur = self._conn.cursor()
        try:
            cur.execute(
                "UPDATE teams SET active = false WHERE active AND player_id = "
                "(SELECT player_id FROM teams WHERE team_id = %s::uuid)",
                (str(team_id),),
            )
            cur.execute("UPDATE teams SET active = true WHERE team_id = %s::uuid", (str(team_id),))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()
        return self.get_team(team_id)

    def _reward_row(self, cur, run_id: uuid.UUID):
        cur.execute(
            "SELECT player_id, owned_id, monster_id, source, iv_hp, iv_attack, iv_defence, "
            "gender, obtained_at FROM owned_monsters WHERE run_id = %s::uuid",
            (str(run_id),),
        )
        rows = cur.fetchall()
        if not rows:
            return None
        r = rows[0]
        return uuid.UUID(str(r[0])), OwnedMonster(
            owned_id=uuid.UUID(str(r[1])), monster_id=r[2], source=r[3], iv_hp=r[4],
            iv_attack=r[5], iv_defence=r[6], gender=r[7], obtained_at=r[8],
        )

    def reward_for_run(self, run_id: uuid.UUID) -> tuple[uuid.UUID, OwnedMonster] | None:
        # (player_id, monster) if this run already gave a reward
        cur = self._conn.cursor()
        try:
            return self._reward_row(cur, run_id)
        finally:
            cur.close()
            self._conn.commit()

    def add_reward(self, player_id: uuid.UUID, run_id: uuid.UUID,
                   monster: NewOwnedMonster) -> tuple[uuid.UUID, OwnedMonster, bool]:
        # returns (player_id, monster, created). if the run already has a reward
        # (also when two requests come at the same time), nothing new is added
        cur = self._conn.cursor()
        try:
            cur.execute(
                "INSERT INTO owned_monsters (owned_id, player_id, monster_id, source, iv_hp, "
                "iv_attack, iv_defence, gender, run_id) "
                "VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s::uuid) "
                "ON CONFLICT (run_id) DO NOTHING RETURNING owned_id",
                (str(monster.owned_id), str(player_id), monster.monster_id, monster.source,
                 monster.iv_hp, monster.iv_attack, monster.iv_defence, monster.gender, str(run_id)),
            )
            created = bool(cur.fetchall())
            owner, saved = self._reward_row(cur, run_id)
            self._conn.commit()
            return owner, saved, created
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def chosen_starter(self, player_id: uuid.UUID) -> str | None:
        cur = self._conn.cursor()
        try:
            cur.execute("SELECT starter_choice FROM players WHERE player_id = %s::uuid", (str(player_id),))
            rows = cur.fetchall()
            return rows[0][0] if rows else None
        finally:
            cur.close()
            self._conn.commit()

    def choose_starter(self, player_id: uuid.UUID, monster: NewOwnedMonster, max_collection: int) -> str:
        # one transaction: the guarded UPDATE lets only one choice through, also for two requests at once
        cur = self._conn.cursor()
        try:
            cur.execute(
                "UPDATE players SET starter_choice = %s WHERE player_id = %s::uuid AND starter_choice IS NULL "
                "RETURNING player_id",
                (monster.monster_id, str(player_id)),
            )
            if not cur.fetchall():
                self._conn.rollback()
                return "already"
            cur.execute("SELECT count(*) FROM owned_monsters WHERE player_id = %s::uuid", (str(player_id),))
            if cur.fetchall()[0][0] >= max_collection:
                self._conn.rollback()
                return "full"
            cur.execute(
                INSERT_OWNED,
                (str(monster.owned_id), str(player_id), monster.monster_id, monster.source,
                 monster.iv_hp, monster.iv_attack, monster.iv_defence, monster.gender),
            )
            self._conn.commit()
            return "ok"
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def rename(self, player_id: uuid.UUID, owned_id: uuid.UUID, nickname: str | None) -> str:
        cur = self._conn.cursor()
        try:
            cur.execute(
                "UPDATE owned_monsters SET nickname = %s WHERE owned_id = %s::uuid AND player_id = %s::uuid "
                "RETURNING owned_id",
                (nickname, str(owned_id), str(player_id)),
            )
            if cur.fetchall():
                self._conn.commit()
                return "ok"
            cur.execute("SELECT 1 FROM owned_monsters WHERE owned_id = %s::uuid", (str(owned_id),))
            found = bool(cur.fetchall())
            self._conn.commit()
            return "forbidden" if found else "missing"
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()
