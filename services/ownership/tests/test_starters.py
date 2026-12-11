"""The starter rule (US-06): a new player starts with an empty collection, tested without the web layer."""

import uuid

from fakes import InMemoryRepo

from app.starters import ensure_starters


def test_new_player_is_registered_with_no_monsters():
    repo, player = InMemoryRepo(), uuid.uuid4()

    assert ensure_starters(repo, player) is True
    assert repo.has_player(player)
    assert repo.collection(player) == []


def test_second_time_does_nothing():
    repo, player = InMemoryRepo(), uuid.uuid4()
    ensure_starters(repo, player)
    repo.add(player, "mon-004")
    before = repo.collection(player)

    assert ensure_starters(repo, player) is False
    assert repo.collection(player) == before
