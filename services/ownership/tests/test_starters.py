"""The starter rule (US-06), tested without the web layer."""

import uuid

import pytest

from app.monsters_client import MonstersUnavailable
from app.starters import STARTER_IV, ensure_starters
from fakes import STARTERS, FakeMonsters, InMemoryRepo


def test_new_player_gets_every_starter_once():
    repo, monsters, player = InMemoryRepo(), FakeMonsters(), uuid.uuid4()

    assert ensure_starters(repo, monsters, player) is True

    owned = repo.collection(player)
    assert sorted(m.monster_id for m in owned) == STARTERS
    for m in owned:
        assert m.source == "starter"
        assert (m.iv_hp, m.iv_attack, m.iv_defence) == (STARTER_IV,) * 3
        assert m.gender in ("male", "female")
    assert len({m.owned_id for m in owned}) == len(owned)


def test_second_time_grants_nothing_and_does_not_ask_monsters():
    repo, monsters, player = InMemoryRepo(), FakeMonsters(), uuid.uuid4()
    ensure_starters(repo, monsters, player)
    first = repo.collection(player)

    assert ensure_starters(repo, monsters, player) is False
    assert repo.collection(player) == first
    assert monsters.calls == 1


def test_monsters_down_grants_nothing_so_a_retry_works():
    repo, player = InMemoryRepo(), uuid.uuid4()

    with pytest.raises(MonstersUnavailable):
        ensure_starters(repo, FakeMonsters(fail=True), player)
    assert repo.collection(player) == []
    assert not repo.has_player(player)

    assert ensure_starters(repo, FakeMonsters(), player) is True
    assert len(repo.collection(player)) == len(STARTERS)
