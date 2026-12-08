"""Database tables and queries for the account service."""

import uuid
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PlayerRecord:
    id: uuid.UUID
    username: str
    display_name: str
    avatar: str
    password_hash: str
    failed_attempts: int
    locked_seconds: int  # seconds of lockout left, 0 if not locked


class AccountRepository(Protocol):
    def create_player(self, username: str, password_hash: str) -> PlayerRecord | None:
        """None if the username is already taken."""
    def by_username(self, username: str) -> PlayerRecord | None: ...
    def by_id(self, player_id: uuid.UUID) -> PlayerRecord | None: ...
    def record_failure(self, player_id: uuid.UUID, max_attempts: int,
                       lock_seconds: int) -> int:
        """Counts one failed login. Returns the lockout seconds (0 if not locked now)."""
    def reset_failures(self, player_id: uuid.UUID) -> None: ...
    def update_profile(self, player_id: uuid.UUID, display_name: str | None,
                       avatar: str | None) -> PlayerRecord: ...
    def revoke_token(self, jti: str, expires_at: int) -> None: ...
    def is_revoked(self, jti: str) -> bool: ...
    def faction(self, player_id: uuid.UUID) -> str | None: ...
    def choose_faction(self, player_id: uuid.UUID, faction: str) -> bool:
        """US-08: False if the player already has a faction (nothing changes then)."""


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS players (
        id               UUID PRIMARY KEY,
        username         TEXT NOT NULL UNIQUE,
        display_name     TEXT NOT NULL,
        avatar           TEXT NOT NULL DEFAULT 'default',
        password_hash    TEXT NOT NULL,
        failed_attempts  INTEGER NOT NULL DEFAULT 0,
        locked_until     TIMESTAMPTZ,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    # logged-out tokens, kept until they would have expired anyway
    """
    CREATE TABLE IF NOT EXISTS revoked_tokens (
        jti         TEXT PRIMARY KEY,
        expires_at  TIMESTAMPTZ NOT NULL
    )
    """,
    # US-08: chosen once
    "ALTER TABLE players ADD COLUMN IF NOT EXISTS faction TEXT",
]


def init_schema(conn) -> None:
    cur = conn.cursor()
    try:
        for statement in SCHEMA:
            cur.execute(statement)
        conn.commit()
    finally:
        cur.close()


def _record(row) -> PlayerRecord:
    return PlayerRecord(uuid.UUID(str(row[0])), row[1], row[2], row[3], row[4], row[5], row[6])


class PostgresAccountRepository:
    def __init__(self, conn) -> None:
        self._conn = conn

    def _one(self, sql: str, params: tuple) -> PlayerRecord | None:
        cur = self._conn.cursor()
        try:
            cur.execute(sql, params)
            row = cur.fetchone()
            self._conn.commit()
            return _record(row) if row else None
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def create_player(self, username, password_hash):
        # the UNIQUE constraint decides who wins when two requests race
        return self._one(
            """INSERT INTO players (id, username, display_name, password_hash)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (username) DO NOTHING
                RETURNING id, username, display_name, avatar, password_hash, failed_attempts,
                       CASE WHEN locked_until > now()
                            THEN CEIL(EXTRACT(EPOCH FROM (locked_until - now())))::int ELSE 0 END""",
            (str(uuid.uuid4()), username, username, password_hash),
        )

    def by_username(self, username):
        return self._one("""SELECT id, username, display_name, avatar, password_hash, failed_attempts,
                       CASE WHEN locked_until > now()
                            THEN CEIL(EXTRACT(EPOCH FROM (locked_until - now())))::int ELSE 0 END FROM players WHERE username = %s""", (username,))

    def by_id(self, player_id):
        return self._one("""SELECT id, username, display_name, avatar, password_hash, failed_attempts,
                       CASE WHEN locked_until > now()
                            THEN CEIL(EXTRACT(EPOCH FROM (locked_until - now())))::int ELSE 0 END FROM players WHERE id = %s""", (str(player_id),))

    def record_failure(self, player_id, max_attempts, lock_seconds):
        # one atomic UPDATE: an old lockout that already ended starts a new count
        cur = self._conn.cursor()
        try:
            cur.execute(
                """UPDATE players SET
                     failed_attempts = CASE WHEN locked_until IS NOT NULL AND locked_until <= now()
                                            THEN 1 ELSE failed_attempts + 1 END,
                     locked_until = CASE
                       WHEN (CASE WHEN locked_until IS NOT NULL AND locked_until <= now()
                                  THEN 1 ELSE failed_attempts + 1 END) >= %s
                       THEN now() + make_interval(secs => %s)
                       ELSE NULL END
                   WHERE id = %s
                   RETURNING CASE WHEN locked_until > now()
                     THEN CEIL(EXTRACT(EPOCH FROM (locked_until - now())))::int ELSE 0 END""",
                (max_attempts, lock_seconds, str(player_id)),
            )
            row = cur.fetchone()
            self._conn.commit()
            return int(row[0]) if row else 0
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def reset_failures(self, player_id):
        cur = self._conn.cursor()
        try:
            cur.execute("UPDATE players SET failed_attempts = 0, locked_until = NULL WHERE id = %s",
                        (str(player_id),))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def update_profile(self, player_id, display_name, avatar):
        record = self._one(
            """UPDATE players SET display_name = COALESCE(%s, display_name),
                                   avatar = COALESCE(%s, avatar)
                WHERE id = %s RETURNING id, username, display_name, avatar, password_hash, failed_attempts,
                       CASE WHEN locked_until > now()
                            THEN CEIL(EXTRACT(EPOCH FROM (locked_until - now())))::int ELSE 0 END""",
            (display_name, avatar, str(player_id)),
        )
        if record is None:  # the caller checked that the player exists
            raise LookupError("player not found")
        return record

    def revoke_token(self, jti, expires_at):
        cur = self._conn.cursor()
        try:
            cur.execute("DELETE FROM revoked_tokens WHERE expires_at < now()")
            cur.execute(
                """INSERT INTO revoked_tokens (jti, expires_at) VALUES (%s, to_timestamp(%s))
                   ON CONFLICT (jti) DO NOTHING""",
                (jti, expires_at),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def is_revoked(self, jti):
        cur = self._conn.cursor()
        try:
            cur.execute("SELECT 1 FROM revoked_tokens WHERE jti = %s", (jti,))
            found = cur.fetchone() is not None
            self._conn.commit()
            return found
        finally:
            cur.close()

    def faction(self, player_id):
        cur = self._conn.cursor()
        try:
            cur.execute("SELECT faction FROM players WHERE id = %s", (str(player_id),))
            row = cur.fetchone()
            self._conn.commit()
            return row[0] if row else None
        finally:
            cur.close()

    def choose_faction(self, player_id, faction):
        # the guarded UPDATE lets only the first choice through, also for two requests at once
        cur = self._conn.cursor()
        try:
            cur.execute("UPDATE players SET faction = %s WHERE id = %s AND faction IS NULL RETURNING id",
                        (faction, str(player_id)))
            chosen = cur.fetchone() is not None
            self._conn.commit()
            return chosen
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()
