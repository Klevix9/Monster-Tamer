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


class OwnershipRepository(Protocol):
    def has_player(self, player_id: uuid.UUID) -> bool: ...
    def grant_starters(self, player_id: uuid.UUID, starters: list[NewOwnedMonster]) -> bool: ...
    def collection(self, player_id: uuid.UUID) -> list[OwnedMonster]: ...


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
                "obtained_at FROM owned_monsters WHERE player_id = %s::uuid "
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
                iv_attack=r[4], iv_defence=r[5], gender=r[6], obtained_at=r[7],
            )
            for r in rows
        ]
