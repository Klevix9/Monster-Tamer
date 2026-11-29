"""Fake database and fake monsters service for the tests."""

import uuid
from datetime import datetime, timedelta, timezone

from app.monsters_client import MonstersUnavailable
from app.repository import NewOwnedMonster, OwnedMonster

STARTERS = ["mon-001", "mon-002", "mon-003"]


class InMemoryRepo:
    def __init__(self) -> None:
        self.players: set[uuid.UUID] = set()
        self.owned: dict[uuid.UUID, list[OwnedMonster]] = {}
        self._clock = datetime(2026, 11, 1, tzinfo=timezone.utc)

    def _now(self) -> datetime:
        self._clock += timedelta(seconds=1)
        return self._clock

    def has_player(self, player_id):
        return player_id in self.players

    def grant_starters(self, player_id, starters):
        if player_id in self.players:
            return False
        self.players.add(player_id)
        now = self._now()
        self.owned.setdefault(player_id, []).extend(
            OwnedMonster(**vars(m), obtained_at=now) for m in starters
        )
        return True

    def collection(self, player_id):
        return sorted(self.owned.get(player_id, []), key=lambda m: (m.obtained_at, m.monster_id))

    # add a monster directly, for test setup
    def add(self, player_id, monster_id, source="encounter"):
        self.players.add(player_id)
        self.owned.setdefault(player_id, []).append(
            OwnedMonster(
                owned_id=uuid.uuid4(), monster_id=monster_id, source=source,
                iv_hp=1, iv_attack=2, iv_defence=3, gender="female", obtained_at=self._now(),
            )
        )


class FakeMonsters:
    def __init__(self, ids=None, fail=False) -> None:
        self.ids = list(ids or STARTERS)
        self.fail = fail
        self.calls = 0

    def starter_ids(self):
        self.calls += 1
        if self.fail:
            raise MonstersUnavailable("monsters is down (fake)")
        return list(self.ids)


__all__ = ["InMemoryRepo", "FakeMonsters", "STARTERS", "NewOwnedMonster"]
