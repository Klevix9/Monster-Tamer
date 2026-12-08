"""In-memory stand-ins for the database and the other services."""

import uuid
from datetime import datetime, timedelta, timezone

from app.clients import Rejected, Unavailable
from app.repository import ACTIVE, Run


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

    def advance(self, **kw) -> None:
        self.now += timedelta(**kw)


class InMemoryRepo:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.runs: dict[uuid.UUID, Run] = {}
        self.challenges: list = []

    def _put(self, run: Run, **changes) -> Run:
        new = Run(**{**run.__dict__, **changes})
        self.runs[run.run_id] = new
        return new

    def create_run(self, run_id, player_id, encounter_id, team, wild, minutes, battle=None):
        if any(r.player_id == player_id and r.status == ACTIVE for r in self.runs.values()):
            return None
        run = Run(run_id, player_id, encounter_id, ACTIVE, team, wild, self.clock.now,
                  self.clock.now + timedelta(minutes=minutes), None, None, None, "none", "pending", battle)
        self.runs[run_id] = run
        return run

    def get_run(self, run_id):
        return self.runs.get(run_id)

    def expire_overdue(self, player_id=None):
        for run in list(self.runs.values()):
            if run.status == ACTIVE and run.expires_at <= self.clock.now and player_id in (None, run.player_id):
                self._put(run, status="expired", ended_at=run.expires_at, history_state="pending")

    def _turn_ok(self, run, expected_turn):
        return expected_turn is None or (run.battle or {}).get("turn", 0) == expected_turn

    def save_turn(self, run_id, expected_turn, battle, minutes):
        run = self.runs.get(run_id)
        if (run is None or run.status != ACTIVE or run.expires_at <= self.clock.now
                or not self._turn_ok(run, expected_turn)):
            return None
        return self._put(run, battle=battle, expires_at=self.clock.now + timedelta(minutes=minutes))

    def finish_run(self, run_id, status, outcome, reward, battle=None, expected_turn=None):
        run = self.runs.get(run_id)
        if (run is None or run.status != ACTIVE or run.expires_at <= self.clock.now
                or not self._turn_ok(run, expected_turn)):
            return None
        return self._put(run, status=status, ended_at=self.clock.now, outcome=outcome, reward=reward,
                         reward_state="pending" if reward else "none", history_state="pending",
                         battle=battle or run.battle)

    def mark_reward_done(self, run_id, owned_id):
        run = self.runs[run_id]
        if run.reward_state == "pending":
            self._put(run, reward_state="done", reward={**run.reward, "owned_id": str(owned_id)})

    def mark_reward_dropped(self, run_id):
        run = self.runs[run_id]
        if run.reward_state == "pending":
            self._put(run, reward_state="none")

    def mark_history_done(self, run_id):
        self._put(self.runs[run_id], history_state="done")

    def create_challenge(self, challenge):
        self.challenges.append(challenge)

    def get_challenge(self, challenge_id):
        return next((c for c in self.challenges if c.challenge_id == challenge_id), None)

    def challenges_of(self, player_id, limit):
        mine = [c for c in self.challenges if player_id in (c.challenger_id, c.opponent_id)]
        return sorted(mine, key=lambda c: c.created_at, reverse=True)[:limit]

    def pending(self, limit):
        return [r for r in self.runs.values() if r.ended_at and
                (r.reward_state == "pending" or r.history_state == "pending")][:limit]


# species stats like seed/monsters.json
SPECIES = {
    "mon-001": ("Flameling", ["fire"], 60, 70, 40, 75),
    "mon-002": ("Aquaris", ["water"], 70, 55, 60, 50),
    "mon-003": ("Stonehorn", ["earth"], 80, 45, 80, 25),
    "mon-004": ("Emberpup", ["fire"], 50, 60, 35, 80),
    "mon-005": ("Bubbleback", ["water"], 65, 45, 55, 30),
    "mon-006": ("Pebblit", ["earth"], 70, 40, 70, 20),
    "mon-007": ("Shadowling", ["dark"], 55, 65, 40, 85),
    "mon-009": ("Tidecaller", ["water"], 85, 70, 65, 70),
    "mon-011": ("Duskfang", ["dark"], 65, 90, 50, 80),
    "mon-012": ("Infernox", ["fire", "dark"], 90, 100, 70, 60),
}


class FakeMonsters:
    def __init__(self) -> None:
        self.down = False

    def details(self, monster_ids):
        if self.down:
            raise Unavailable("monsters is down")
        out = {}
        for i in set(monster_ids):
            name, elements, hp, atk, dfn, spd = SPECIES[i]
            out[i] = {"id": i, "name": name, "elements": elements,
                      "stats": {"hp": hp, "attack": atk, "defence": dfn, "speed": spd}}
        return out


class FakeOwnership:
    """Knows teams {team_id: (player_id, members, valid, violations)} and keeps the rewards."""

    def __init__(self) -> None:
        self.teams: dict[uuid.UUID, tuple] = {}
        self.rewards: dict[uuid.UUID, dict] = {}
        self.down = False
        self.reward_calls = 0
        self.refuse = False
        self.active: dict = {}  # player_id -> team_id of their active team (US-27)

    def add_team(self, player_id, monster_ids, ivs=(5, 5, 5), valid=True, violations=()):
        """ivs: one (hp, attack, defence) for everybody, or a list with one per monster."""
        team_id = uuid.uuid4()
        per_member = list(ivs) if isinstance(ivs, list) else [ivs] * len(monster_ids)
        members = [{"owned_id": str(uuid.uuid4()), "monster_id": m,
                    "ivs": {"hp": v[0], "attack": v[1], "defence": v[2]}, "gender": "female"}
                   for m, v in zip(monster_ids, per_member)]
        self.teams[team_id] = (player_id, members, valid, list(violations))
        return team_id

    def team(self, player_id, team_id):
        if self.down:
            raise Unavailable("ownership is down")
        if team_id not in self.teams:
            return 404, None
        owner, members, valid, violations = self.teams[team_id]
        if owner != player_id:
            return 403, None
        return 200, {"team_id": str(team_id), "player_id": str(owner), "members": members,
                     "valid": valid, "violations": violations}

    def active_team(self, player_id):
        if self.down:
            raise Unavailable("ownership is down")
        if player_id not in self.active:
            return 404, None
        return self.team(player_id, self.active[player_id])

    def reward(self, player_id, run_id, monster_id, ivs, gender):
        self.reward_calls += 1
        if self.down:
            raise Unavailable("ownership is down")
        if self.refuse:
            raise Rejected(404, {"error": "monster_not_found"})
        if run_id not in self.rewards:  # idempotent on run_id, like the real service
            self.rewards[run_id] = {"owned_id": str(uuid.uuid4()), "monster_id": monster_id,
                                    "ivs": ivs, "gender": gender, "player_id": player_id}
        return self.rewards[run_id]


class FakeHistorian:
    def __init__(self) -> None:
        self.entries: dict[str, dict] = {}
        self.down = False

    def record(self, entry):
        if self.down:
            raise Unavailable("historian is down")
        self.entries.setdefault(entry["run_id"], entry)


class FakeAccount:
    def __init__(self) -> None:
        self.friends: set[frozenset] = set()
        self.down = False

    def befriend(self, a, b):
        self.friends.add(frozenset((a, b)))

    def are_friends(self, a, b):
        if self.down:
            raise Unavailable("account is down")
        return frozenset((a, b)) in self.friends
