"""Tests for the ownership endpoints (no database needed)."""

import uuid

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

def test_new_player_starts_with_an_empty_collection(client, repo, monsters):
    player = uuid.uuid4()
    response = client.get("/collection", headers=auth(player))
    assert response.status_code == 200
    assert response.json() == []
    assert repo.has_player(player)
    assert monsters.calls == 0  # Monsters is only asked when the player chooses a starter


def test_the_chosen_starter_shows_in_the_collection(client):
    player = uuid.uuid4()
    client.post("/collection/starter", json={"monster_id": "mon-003"}, headers=auth(player))
    body = client.get("/collection", headers=auth(player)).json()
    assert [m["monster_id"] for m in body] == ["mon-003"]
    m = body[0]
    assert m["source"] == "starter"
    assert m["ivs"] == {"hp": 7, "attack": 7, "defence": 7}
    assert m["gender"] in ("male", "female")
    assert uuid.UUID(m["owned_id"])
    assert m["obtained_at"]


def test_collection_works_even_if_monsters_is_down(client, monsters):
    monsters.fail = True
    response = client.get("/collection", headers=auth())
    assert response.status_code == 200
    assert response.json() == []


def test_choosing_a_starter_while_monsters_is_down_is_503_and_retry_works(client, monsters):
    player = uuid.uuid4()
    monsters.fail = True
    response = client.post("/collection/starter", json={"monster_id": "mon-001"}, headers=auth(player))
    assert response.status_code == 503
    assert response.json()["error"] == "service_unavailable"

    monsters.fail = False
    response = client.post("/collection/starter", json={"monster_id": "mon-001"}, headers=auth(player))
    assert response.status_code == 201


# my collection

def test_players_only_see_their_own_monsters(client, repo):
    alice, bob = uuid.uuid4(), uuid.uuid4()
    client.post("/collection/starter", json={"monster_id": "mon-001"}, headers=auth(alice))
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

def test_internal_starters_201_then_200_and_no_monsters(client):
    player = uuid.uuid4()
    first = client.post(f"/internal/players/{player}/starters")
    second = client.post(f"/internal/players/{player}/starters")

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json() == second.json() == []


def test_internal_starters_lists_the_chosen_starter(client):
    player = uuid.uuid4()
    client.post("/collection/starter", json={"monster_id": "mon-002"}, headers=auth(player))
    response = client.post(f"/internal/players/{player}/starters")

    assert response.status_code == 200
    assert [m["monster_id"] for m in response.json()] == ["mon-002"]


def test_internal_starters_rejects_bad_player_id(client):
    response = client.post("/internal/players/not-a-uuid/starters")
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
