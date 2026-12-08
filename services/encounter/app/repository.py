"""Database tables and queries for the encounter service (runs)."""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

ACTIVE = "in_progress"
ENDED = ("success", "failure", "expired", "abandoned")


@dataclass(frozen=True)
class Run:
    run_id: uuid.UUID
    player_id: uuid.UUID
    encounter_id: str
    status: str
    team: list[dict]          # snapshot taken when the run started
    wild: dict                # the wild monster with its stats after the difficulty
    started_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    outcome: dict | None
    reward: dict | None       # {monster_id, ivs, gender, owned_id|None}
    reward_state: str         # none | pending | done
    history_state: str        # pending | done (only meaningful once the run ended)
    battle: dict | None = None  # the turn-by-turn state (battle.BattleState), None for older runs


@dataclass(frozen=True)
class Challenge:
    challenge_id: uuid.UUID
    challenger_id: uuid.UUID
    opponent_id: uuid.UUID
    challenger_team: list
    opponent_team: list
    seed: str
    winner: str  # "challenger", "opponent" or "draw"
    rounds: int
    created_at: datetime


class RunRepository(Protocol):
    def create_run(self, run_id: uuid.UUID, player_id: uuid.UUID, encounter_id: str,
                   team: list[dict], wild: dict, minutes: int, battle: dict | None = None) -> Run | None:
        """None if the player already has a run in progress."""
    def get_run(self, run_id: uuid.UUID) -> Run | None: ...
    def expire_overdue(self, player_id: uuid.UUID | None = None) -> None:
        """Marks runs past their time as expired (a failure, nothing is lost)."""
    def save_turn(self, run_id: uuid.UUID, expected_turn: int, battle: dict, minutes: int) -> Run | None:
        """Saves the battle after one turn and gives the run another `minutes` of idle time.

        Only if the run is still in progress, not overdue and still at expected_turn, so two
        requests for the same turn can never both be played. None if not saved.
        """
    def finish_run(self, run_id: uuid.UUID, status: str, outcome: dict | None,
                   reward: dict | None, battle: dict | None = None,
                   expected_turn: int | None = None) -> Run | None:
        """Ends a run that is still in progress and not overdue, in one atomic step.

        With expected_turn, also only if the battle is still at that turn.
        Returns None if it was not possible (already ended, overdue or another turn was played).
        """
    def mark_reward_done(self, run_id: uuid.UUID, owned_id: uuid.UUID) -> None: ...
    def mark_reward_dropped(self, run_id: uuid.UUID) -> None: ...
    def mark_history_done(self, run_id: uuid.UUID) -> None: ...
    # US-27: a challenge is resolved when it is created, so it is stored once and never changes
    def create_challenge(self, challenge: Challenge) -> None: ...
    def get_challenge(self, challenge_id: uuid.UUID) -> Challenge | None: ...
    def challenges_of(self, player_id: uuid.UUID, limit: int) -> list[Challenge]: ...
    def pending(self, limit: int) -> list[Run]:
        """Ended runs whose reward or history entry still has to be delivered."""


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS runs (
        run_id         UUID PRIMARY KEY,
        player_id      UUID NOT NULL,
        encounter_id   TEXT NOT NULL,
        status         TEXT NOT NULL CHECK (status IN ('in_progress','success','failure','expired','abandoned')),
        team           JSONB NOT NULL,
        wild           JSONB NOT NULL,
        started_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at     TIMESTAMPTZ NOT NULL,
        ended_at       TIMESTAMPTZ,
        outcome        JSONB,
        reward         JSONB,
        reward_state   TEXT NOT NULL DEFAULT 'none' CHECK (reward_state IN ('none','pending','done')),
        history_state  TEXT NOT NULL DEFAULT 'pending' CHECK (history_state IN ('pending','done'))
    )
    """,
    # a player can have only one run in progress (US-18), also with two requests at once
    """
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_run_per_player
        ON runs (player_id) WHERE status = 'in_progress'
    """,
    # added with turn-based battles (US-22); IF NOT EXISTS so existing databases get it too
    "ALTER TABLE runs ADD COLUMN IF NOT EXISTS battle JSONB",
    "CREATE INDEX IF NOT EXISTS runs_pending ON runs (ended_at) WHERE ended_at IS NOT NULL AND "
    "(reward_state = 'pending' OR history_state = 'pending')",
    # US-27: challenges between friends, recorded for both players
    """
    CREATE TABLE IF NOT EXISTS challenges (
        challenge_id     UUID PRIMARY KEY,
        challenger_id    UUID NOT NULL,
        opponent_id      UUID NOT NULL,
        challenger_team  JSONB NOT NULL,
        opponent_team    JSONB NOT NULL,
        seed             TEXT NOT NULL,
        winner           TEXT NOT NULL CHECK (winner IN ('challenger','opponent','draw')),
        rounds           INTEGER NOT NULL,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
        CHECK (challenger_id <> opponent_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS challenges_by_challenger ON challenges (challenger_id, created_at)",
    "CREATE INDEX IF NOT EXISTS challenges_by_opponent ON challenges (opponent_id, created_at)",
]


def init_schema(conn) -> None:
    cur = conn.cursor()
    try:
        for statement in SCHEMA:
            cur.execute(statement)
        conn.commit()
    finally:
        cur.close()


_SELECT = """SELECT run_id, player_id, encounter_id, status, team, wild, started_at, expires_at,
                    ended_at, outcome, reward, reward_state, history_state, battle FROM runs"""


def _json(value):
    # pg8000 gives JSONB back already decoded
    if isinstance(value, str):
        return json.loads(value)
    return value


def _run(row) -> Run:
    return Run(
        uuid.UUID(str(row[0])), uuid.UUID(str(row[1])), row[2], row[3], _json(row[4]), _json(row[5]),
        row[6], row[7], row[8], _json(row[9]), _json(row[10]), row[11], row[12], _json(row[13]),
    )


class PostgresRunRepository:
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

    def create_run(self, run_id, player_id, encounter_id, team, wild, minutes, battle=None):
        # the unique index decides when two starts race: the second one inserts nothing
        row = self._exec(
            """INSERT INTO runs (run_id, player_id, encounter_id, status, team, wild, expires_at, battle)
               VALUES (%s, %s, %s, 'in_progress', %s::jsonb, %s::jsonb, now() + make_interval(mins => %s), %s::jsonb)
               ON CONFLICT DO NOTHING
               RETURNING run_id""",
            (str(run_id), str(player_id), encounter_id, json.dumps(team), json.dumps(wild), minutes,
             json.dumps(battle) if battle else None),
            fetch="one",
        )
        return self.get_run(run_id) if row else None

    def get_run(self, run_id):
        row = self._exec(_SELECT + " WHERE run_id = %s", (str(run_id),), fetch="one")
        return _run(row) if row else None

    def expire_overdue(self, player_id=None):
        # an expired run counts as a failure; its history entry is still sent
        self._exec(
            """UPDATE runs SET status = 'expired', ended_at = expires_at, history_state = 'pending'
               WHERE status = 'in_progress' AND expires_at <= now()
                 AND (%s::uuid IS NULL OR player_id = %s::uuid)""",
            (str(player_id) if player_id else None, str(player_id) if player_id else None),
        )

    def save_turn(self, run_id, expected_turn, battle, minutes):
        # the turn check makes a double click or a second tab play a turn only once
        row = self._exec(
            """UPDATE runs SET battle = %s::jsonb, expires_at = now() + make_interval(mins => %s)
               WHERE run_id = %s AND status = 'in_progress' AND expires_at > now()
                 AND COALESCE((battle->>'turn')::int, 0) = %s
               RETURNING run_id""",
            (json.dumps(battle), minutes, str(run_id), expected_turn),
            fetch="one",
        )
        return self.get_run(run_id) if row else None

    def finish_run(self, run_id, status, outcome, reward, battle=None, expected_turn=None):
        # one UPDATE: only one request can ever move a run out of in_progress
        row = self._exec(
            """UPDATE runs SET status = %s, ended_at = now(), outcome = %s::jsonb, reward = %s::jsonb,
                      reward_state = CASE WHEN %s::jsonb IS NULL THEN 'none' ELSE 'pending' END,
                      history_state = 'pending', battle = COALESCE(%s::jsonb, battle)
               WHERE run_id = %s AND status = 'in_progress' AND expires_at > now()
                 AND (%s::int IS NULL OR COALESCE((battle->>'turn')::int, 0) = %s::int)
               RETURNING run_id""",
            (status, json.dumps(outcome) if outcome else None, json.dumps(reward) if reward else None,
             json.dumps(reward) if reward else None, json.dumps(battle) if battle else None, str(run_id),
             expected_turn, expected_turn),
            fetch="one",
        )
        return self.get_run(run_id) if row else None

    def mark_reward_done(self, run_id, owned_id):
        self._exec(
            """UPDATE runs SET reward_state = 'done', reward = jsonb_set(reward, '{owned_id}', to_jsonb(%s::text))
               WHERE run_id = %s AND reward_state = 'pending'""",
            (str(owned_id), str(run_id)),
        )

    def mark_reward_dropped(self, run_id):
        # the reward was refused for good (for example the monster no longer exists)
        self._exec("UPDATE runs SET reward_state = 'none' WHERE run_id = %s AND reward_state = 'pending'",
                   (str(run_id),))

    def mark_history_done(self, run_id):
        self._exec("UPDATE runs SET history_state = 'done' WHERE run_id = %s", (str(run_id),))

    def pending(self, limit):
        rows = self._exec(
            _SELECT + """ WHERE ended_at IS NOT NULL AND (reward_state = 'pending' OR history_state = 'pending')
                          ORDER BY ended_at LIMIT %s""",
            (limit,), fetch="all",
        )
        return [_run(r) for r in rows]

    # ---- US-27 challenges
    _CHALLENGE = """SELECT challenge_id, challenger_id, opponent_id, challenger_team, opponent_team, seed, winner,
                           rounds, created_at FROM challenges"""

    @staticmethod
    def _challenge(r) -> Challenge:
        return Challenge(uuid.UUID(str(r[0])), uuid.UUID(str(r[1])), uuid.UUID(str(r[2])), r[3], r[4], r[5],
                         r[6], r[7], r[8])

    def create_challenge(self, challenge):
        c = challenge
        self._exec(
            """INSERT INTO challenges (challenge_id, challenger_id, opponent_id, challenger_team, opponent_team,
                                       seed, winner, rounds, created_at)
               VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)""",
            (str(c.challenge_id), str(c.challenger_id), str(c.opponent_id), json.dumps(c.challenger_team),
             json.dumps(c.opponent_team), c.seed, c.winner, c.rounds, c.created_at),
        )

    def get_challenge(self, challenge_id):
        row = self._exec(self._CHALLENGE + " WHERE challenge_id = %s", (str(challenge_id),), fetch="one")
        return self._challenge(row) if row else None

    def challenges_of(self, player_id, limit):
        rows = self._exec(
            self._CHALLENGE + " WHERE challenger_id = %s OR opponent_id = %s ORDER BY created_at DESC LIMIT %s",
            (str(player_id), str(player_id), limit), fetch="all",
        )
        return [self._challenge(r) for r in rows]
