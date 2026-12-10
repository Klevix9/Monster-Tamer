"""Database tables and queries for the account service."""

import uuid
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class FriendRecord:
    player_id: uuid.UUID
    username: str
    display_name: str
    status: str  # "friend", "incoming" (they asked me) or "outgoing" (I asked them)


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
    # US-26: one row per pair of players, a request until it is accepted
    def friendships(self, player_id: uuid.UUID) -> list[FriendRecord]: ...
    def request_friend(self, player_id: uuid.UUID, other: uuid.UUID) -> str:
        """"requested", "accepted" (they had asked me already), "already_friends" or "already_requested"."""
    def accept_friend(self, player_id: uuid.UUID, other: uuid.UUID) -> bool:
        """False if `other` has no pending request to me."""
    def delete_friendship(self, player_id: uuid.UUID, other: uuid.UUID, incoming_request_only: bool) -> bool:
        """Declines (incoming_request_only) or removes a friend / cancels my request. False if there was none."""
    def are_friends(self, a: uuid.UUID, b: uuid.UUID) -> bool: ...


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
    # US-26: requester asked addressee; accepted once the addressee says yes
    """
    CREATE TABLE IF NOT EXISTS friendships (
        requester   UUID NOT NULL REFERENCES players (id),
        addressee   UUID NOT NULL REFERENCES players (id),
        accepted    BOOLEAN NOT NULL DEFAULT false,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (requester, addressee),
        CHECK (requester <> addressee)
    )
    """,
    # one row per pair, whoever asked: A->B and B->A at the same time cannot both be saved
    """
    CREATE UNIQUE INDEX IF NOT EXISTS one_friendship_per_pair
        ON friendships (LEAST(requester, addressee), GREATEST(requester, addressee))
    """,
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
                            THEN CEIL(EXTRACT(EPOCH FROM (locked_until - now())))::int ELSE 0 END
                       FROM players WHERE username = %s""", (username,))

    def by_id(self, player_id):
        return self._one("""SELECT id, username, display_name, avatar, password_hash, failed_attempts,
                       CASE WHEN locked_until > now()
                            THEN CEIL(EXTRACT(EPOCH FROM (locked_until - now())))::int ELSE 0 END
                       FROM players WHERE id = %s""", (str(player_id),))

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

    # ---- US-26 friends -------------------------------------------------------
    def _run(self, sql: str, params: tuple) -> list:
        cur = self._conn.cursor()
        try:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.description else []
            self._conn.commit()
            return rows
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def friendships(self, player_id):
        rows = self._run(
            """SELECT p.id, p.username, p.display_name,
                      CASE WHEN f.accepted THEN 'friend'
                           WHEN f.addressee = %s THEN 'incoming' ELSE 'outgoing' END
                 FROM friendships f
                 JOIN players p ON p.id = CASE WHEN f.requester = %s THEN f.addressee ELSE f.requester END
                WHERE f.requester = %s OR f.addressee = %s
                ORDER BY p.username""",
            (str(player_id),) * 4,
        )
        return [FriendRecord(uuid.UUID(str(r[0])), r[1], r[2], r[3]) for r in rows]

    def request_friend(self, player_id, other):
        me, them = str(player_id), str(other)
        cur = self._conn.cursor()
        try:
            cur.execute(
                """INSERT INTO friendships (requester, addressee) VALUES (%s, %s)
                   ON CONFLICT DO NOTHING RETURNING requester""",
                (me, them),
            )
            if cur.fetchone():
                self._conn.commit()
                return "requested"
            # the pair already has a row: look at it (locked, so a parallel accept waits)
            cur.execute(
                """SELECT requester, accepted FROM friendships
                    WHERE (requester = %s AND addressee = %s) OR (requester = %s AND addressee = %s)
                    FOR UPDATE""",
                (me, them, them, me),
            )
            row = cur.fetchone()
            if row is None:  # removed in between: the caller may simply try again
                self._conn.rollback()
                return "already_requested"
            if row[1]:
                self._conn.commit()
                return "already_friends"
            if str(row[0]) == me:
                self._conn.commit()
                return "already_requested"
            cur.execute("UPDATE friendships SET accepted = true WHERE requester = %s AND addressee = %s", (them, me))
            self._conn.commit()
            return "accepted"
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def accept_friend(self, player_id, other):
        return bool(self._run(
            """UPDATE friendships SET accepted = true
                WHERE requester = %s AND addressee = %s AND NOT accepted RETURNING requester""",
            (str(other), str(player_id)),
        ))

    def delete_friendship(self, player_id, other, incoming_request_only):
        me, them = str(player_id), str(other)
        if incoming_request_only:
            sql = "DELETE FROM friendships WHERE requester = %s AND addressee = %s AND NOT accepted RETURNING requester"
            params: tuple = (them, me)
        else:
            sql = """DELETE FROM friendships
                      WHERE (requester = %s AND addressee = %s)
                         OR (requester = %s AND addressee = %s AND accepted) RETURNING requester"""
            params = (me, them, them, me)
        return bool(self._run(sql, params))

    def are_friends(self, a, b):
        return bool(self._run(
            """SELECT 1 FROM friendships WHERE accepted
                 AND ((requester = %s AND addressee = %s) OR (requester = %s AND addressee = %s))""",
            (str(a), str(b), str(b), str(a)),
        ))
