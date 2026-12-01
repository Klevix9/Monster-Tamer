"""Database table and queries for the historian service."""

import json
import uuid
from datetime import datetime
from typing import Protocol


class HistoryRepository(Protocol):
    def record(self, entry: dict) -> str:
        """Stores a finished run. Returns 'created', 'same' (already stored with the same
        data) or 'conflict' (a different result is already stored for this run)."""
    def get(self, run_id: uuid.UUID) -> dict | None: ...
    def list_for(self, player_id: uuid.UUID, limit: int, offset: int) -> list[dict]: ...


SCHEMA = [
    # entries are only ever added, never changed
    """
    CREATE TABLE IF NOT EXISTS history (
        run_id      UUID PRIMARY KEY,
        player_id   UUID NOT NULL,
        ended_at    TIMESTAMPTZ NOT NULL,
        entry       JSONB NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS history_by_player ON history (player_id, ended_at DESC)",
]


def init_schema(conn) -> None:
    cur = conn.cursor()
    try:
        for statement in SCHEMA:
            cur.execute(statement)
        conn.commit()
    finally:
        cur.close()


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


class PostgresHistoryRepository:
    def __init__(self, conn) -> None:
        self._conn = conn

    def _exec(self, sql: str, params: tuple = (), fetch: str | None = None):
        cur = self._conn.cursor()
        try:
            cur.execute(sql, params)
            result = cur.fetchone() if fetch == "one" else cur.fetchall() if fetch == "all" else None
            self._conn.commit()
            return result
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    def record(self, entry):
        ended = datetime.fromisoformat(entry["ended_at"].replace("Z", "+00:00"))
        row = self._exec(
            """INSERT INTO history (run_id, player_id, ended_at, entry) VALUES (%s, %s, %s, %s::jsonb)
               ON CONFLICT (run_id) DO NOTHING RETURNING run_id""",
            (entry["run_id"], entry["player_id"], ended, json.dumps(entry)), fetch="one",
        )
        if row:
            return "created"
        stored = self.get(uuid.UUID(entry["run_id"]))
        return "same" if stored == entry else "conflict"

    def get(self, run_id):
        row = self._exec("SELECT entry FROM history WHERE run_id = %s", (str(run_id),), fetch="one")
        return _json(row[0]) if row else None

    def list_for(self, player_id, limit, offset):
        rows = self._exec(
            """SELECT entry FROM history WHERE player_id = %s
               ORDER BY ended_at DESC, run_id LIMIT %s OFFSET %s""",
            (str(player_id), limit, offset), fetch="all",
        )
        return [_json(r[0]) for r in rows]
