"""US-07: a new player chooses their one starter, once."""

import uuid

from fakes import STARTERS
from helpers import make_token

from app.rules import MAX_COLLECTION
from app.starters import PARTNER_IV


def auth(player):
    return {"Authorization": f"Bearer {make_token(sub=player)}"}


def test_a_new_player_sees_the_starter_options(client):
    player = uuid.uuid4()
    body = client.get("/collection/starter", headers=auth(player)).json()
    assert body == {"chosen": None, "options": STARTERS}


def test_choosing_a_starter_adds_it_as_the_first_monster(client):
    player = uuid.uuid4()
    response = client.post("/collection/starter", json={"monster_id": "mon-002"}, headers=auth(player))
    assert response.status_code == 201
    partner = response.json()
    assert partner["monster_id"] == "mon-002" and partner["source"] == "starter"
    assert partner["ivs"] == {"hp": PARTNER_IV, "attack": PARTNER_IV, "defence": PARTNER_IV}
    collection = client.get("/collection", headers=auth(player)).json()
    assert [m["monster_id"] for m in collection] == ["mon-002"]  # the chosen starter is the only monster
    assert client.get("/collection/starter", headers=auth(player)).json()["chosen"] == "mon-002"


def test_a_monster_that_is_not_a_starter_is_rejected(client):
    player = uuid.uuid4()
    response = client.post("/collection/starter", json={"monster_id": "mon-011"}, headers=auth(player))
    assert response.status_code == 422 and response.json()["error"] == "not_a_starter"
    assert client.get("/collection", headers=auth(player)).json() == []


def test_a_second_choice_is_rejected(client):
    player = uuid.uuid4()
    client.post("/collection/starter", json={"monster_id": "mon-001"}, headers=auth(player))
    response = client.post("/collection/starter", json={"monster_id": "mon-003"}, headers=auth(player))
    assert response.status_code == 409 and response.json()["error"] == "starter_already_chosen"
    assert [m["monster_id"] for m in client.get("/collection", headers=auth(player)).json()] == ["mon-001"]


def test_a_full_collection_cannot_take_the_starter(client, repo):
    player = uuid.uuid4()
    client.get("/collection", headers=auth(player))
    for _ in range(MAX_COLLECTION):
        repo.add(player, "mon-004")
    response = client.post("/collection/starter", json={"monster_id": "mon-001"}, headers=auth(player))
    assert response.status_code == 409 and response.json()["error"] == "collection_full"
    assert client.get("/collection/starter", headers=auth(player)).json()["chosen"] is None  # can still choose later


def test_extra_fields_and_bad_ids_are_rejected(client):
    player = uuid.uuid4()
    extra = client.post("/collection/starter", json={"monster_id": "mon-001", "ivs": {"hp": 10}}, headers=auth(player))
    bad = client.post("/collection/starter", json={"monster_id": "MON 1"}, headers=auth(player))
    assert extra.status_code == 400 and bad.status_code == 400


def test_choosing_needs_a_login(client):
    assert client.post("/collection/starter", json={"monster_id": "mon-001"}).status_code == 401
