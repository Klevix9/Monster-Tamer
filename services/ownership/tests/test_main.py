"""Tests for the ownership endpoints (no database needed)."""

import uuid

from fakes import STARTERS
from helpers import make_token


def auth(player=None):
    return {"Authorization": f"Bearer {make_token(sub=player or uuid.uuid4())}"}


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# no token or bad token -> 401

def test_collection_without_token_is_401(client):
    response = client.get("/collection")
    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized", "message": "Please log in again."}
    assert response.headers["www-authenticate"] == "Bearer"


def test_collection_with_basic_auth_is_401(client):
    response = client.get("/collection", headers={"Authorization": "Basic dXNlcjpwYXNz"})
    assert response.status_code == 401


def test_collection_with_bad_token_is_401(client, monsters):
    response = client.get("/collection", headers={"Authorization": "Bearer not.a.token"})
    assert response.status_code == 401
    assert monsters.calls == 0


# starters

def test_new_player_gets_the_three_starters(client):
    response = client.get("/collection", headers=auth())
    assert response.status_code == 200
    body = response.json()
    assert [m["monster_id"] for m in body] == STARTERS
    for m in body:
        assert m["source"] == "starter"
        assert m["ivs"] == {"hp": 5, "attack": 5, "defence": 5}
        assert m["gender"] in ("male", "female")
        assert uuid.UUID(m["owned_id"])
        assert m["obtained_at"]


def test_returning_player_does_not_get_starters_again(client, monsters):
    player = uuid.uuid4()
    first = client.get("/collection", headers=auth(player)).json()
    second = client.get("/collection", headers=auth(player)).json()

    assert second == first
    assert monsters.calls == 1


def test_monsters_down_on_first_visit_is_503_and_retry_works(client, monsters):
    player = uuid.uuid4()
    monsters.fail = True
    response = client.get("/collection", headers=auth(player))
    assert response.status_code == 503
    assert response.json()["error"] == "service_unavailable"

    monsters.fail = False
    assert len(client.get("/collection", headers=auth(player)).json()) == len(STARTERS)


# my collection

def test_players_only_see_their_own_monsters(client, repo):
    alice, bob = uuid.uuid4(), uuid.uuid4()
    client.get("/collection", headers=auth(alice))
    repo.add(bob, "mon-011")

    alice_ids = {m["owned_id"] for m in client.get("/collection", headers=auth(alice)).json()}
    bob_ids = {m["owned_id"] for m in client.get("/collection", headers=auth(bob)).json()}

    assert alice_ids and bob_ids
    assert alice_ids.isdisjoint(bob_ids)


def test_two_of_the_same_species_are_separate_entries(client, repo):
    player = uuid.uuid4()
    client.get("/collection", headers=auth(player))
    repo.add(player, "mon-004")
    repo.add(player, "mon-004")

    body = client.get("/collection", headers=auth(player)).json()
    copies = [m for m in body if m["monster_id"] == "mon-004"]
    assert len(copies) == 2
    assert copies[0]["owned_id"] != copies[1]["owned_id"]


# internal starters endpoint

def test_internal_starters_201_then_200_with_same_monsters(client):
    player = uuid.uuid4()
    first = client.post(f"/internal/players/{player}/starters")
    second = client.post(f"/internal/players/{player}/starters")

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json() == second.json()
    assert [m["monster_id"] for m in first.json()] == STARTERS


def test_internal_then_collection_does_not_grant_twice(client, monsters):
    player = uuid.uuid4()
    client.post(f"/internal/players/{player}/starters")
    body = client.get("/collection", headers=auth(player)).json()

    assert len(body) == len(STARTERS)
    assert monsters.calls == 1


def test_internal_starters_rejects_bad_player_id(client):
    response = client.post("/internal/players/not-a-uuid/starters")
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
