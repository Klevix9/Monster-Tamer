"""Fake database and fake monsters service for the tests."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from app.monsters_client import MonstersUnavailable
from app.repository import NewOwnedMonster, OwnedMonster, Team, TeamMember

STARTERS = ["mon-001", "mon-002", "mon-003"]
CATALOGUE = {f"mon-{i:03d}" for i in range(1, 16)}


class InMemoryRepo:
    def __init__(self) -> None:
        self.players: set[uuid.UUID] = set()
        self.owned: dict[uuid.UUID, list[OwnedMonster]] = {}
        self.teams: dict[uuid.UUID, Team] = {}
        self.rewards: dict[uuid.UUID, tuple[uuid.UUID, OwnedMonster]] = {}
        self.starter_choice: dict[uuid.UUID, str] = {}
        self._clock = datetime(2026, 11, 1, tzinfo=UTC)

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

    def owned_ids(self, player_id, owned_ids):
        return {m.owned_id for m in self.owned.get(player_id, []) if m.owned_id in owned_ids}

    def _members(self, player_id, members):
        species = {m.owned_id: m.monster_id for m in self.owned.get(player_id, [])}
        return tuple(TeamMember(owned_id=i, monster_id=species[i]) for i in members)

    def list_teams(self, player_id):
        mine = [t for t in self.teams.values() if t.player_id == player_id]
        return sorted(mine, key=lambda t: t.created_at)

    def get_team(self, team_id):
        return self.teams.get(team_id)

    def create_team(self, player_id, name, members, max_teams):
        count = len(self.list_teams(player_id))
        if count >= max_teams:
            return None
        now = self._now()
        team = Team(
            team_id=uuid.uuid4(), player_id=player_id, name=name, active=count == 0,
            members=self._members(player_id, members), created_at=now, updated_at=now,
        )
        self.teams[team.team_id] = team
        return team

    def update_team(self, team_id, name, members):
        team = self.teams[team_id]
        self.teams[team_id] = replace(
            team, name=name, members=self._members(team.player_id, members), updated_at=self._now(),
        )
        return self.teams[team_id]

    def delete_team(self, team_id):
        team = self.teams.pop(team_id)
        others = self.list_teams(team.player_id)
        if team.active and others:
            self.teams[others[0].team_id] = replace(others[0], active=True)

    def activate_team(self, team_id):
        player_id = self.teams[team_id].player_id
        for t in self.list_teams(player_id):
            self.teams[t.team_id] = replace(t, active=t.team_id == team_id)
        return self.teams[team_id]

    def reward_for_run(self, run_id):
        return self.rewards.get(run_id)

    def add_reward(self, player_id, run_id, monster):
        if run_id in self.rewards:
            owner, saved = self.rewards[run_id]
            return owner, saved, False
        saved = OwnedMonster(**vars(monster), obtained_at=self._now())
        self.owned.setdefault(player_id, []).append(saved)
        self.rewards[run_id] = (player_id, saved)
        return player_id, saved, True

    def rename(self, player_id, owned_id, nickname):
        for owner, monsters in self.owned.items():
            for i, m in enumerate(monsters):
                if m.owned_id == owned_id:
                    if owner != player_id:
                        return "forbidden"
                    monsters[i] = replace(m, nickname=nickname)
                    return "ok"
        return "missing"

    def chosen_starter(self, player_id):
        return self.starter_choice.get(player_id)

    def choose_starter(self, player_id, monster, max_collection):
        if player_id in self.starter_choice:
            return "already"
        if len(self.owned.get(player_id, [])) >= max_collection:
            return "full"
        self.starter_choice[player_id] = monster.monster_id
        self.owned.setdefault(player_id, []).append(OwnedMonster(**vars(monster), obtained_at=self._now()))
        return "ok"

    # add a monster directly, for test setup
    def add(self, player_id, monster_id, source="encounter", ivs=(1, 2, 3)):
        self.players.add(player_id)
        owned_id = uuid.uuid4()
        self.owned.setdefault(player_id, []).append(
            OwnedMonster(
                owned_id=owned_id, monster_id=monster_id, source=source,
                iv_hp=ivs[0], iv_attack=ivs[1], iv_defence=ivs[2], gender="female", obtained_at=self._now(),
            )
        )
        return owned_id

    # test setup: a player who owns the three starter species (IVs 5/5/5), so teams can be built
    def add_starters(self, player_id):
        return [self.add(player_id, m, "starter", (5, 5, 5)) for m in STARTERS]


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

    def monster_exists(self, monster_id):
        if self.fail:
            raise MonstersUnavailable("monsters is down (fake)")
        return monster_id in CATALOGUE


__all__ = ["InMemoryRepo", "FakeMonsters", "STARTERS", "NewOwnedMonster"]
