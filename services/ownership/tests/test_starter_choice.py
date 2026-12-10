"""US-07: the player chooses one extra starter, once."""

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


def test_choosing_a_starter_adds_it_with_better_ivs(client):
    player = uuid.uuid4()
    response = client.post("/collection/starter", json={"monster_id": "mon-002"}, headers=auth(player))
    assert response.status_code == 201
    partner = response.json()
    assert partner["monster_id"] == "mon-002" and partner["source"] == "starter"
    assert partner["ivs"] == {"hp": PARTNER_IV, "attack": PARTNER_IV, "defence": PARTNER_IV}
    collection = client.get("/collection", headers=auth(player)).json()
    assert len(collection) == len(STARTERS) + 1  # the three US-06 starters and the chosen one
    assert client.get("/collection/starter", headers=auth(player)).json()["chosen"] == "mon-002"


def test_a_monster_that_is_not_a_starter_is_rejected(client):
    player = uuid.uuid4()
    response = client.post("/collection/starter", json={"monster_id": "mon-011"}, headers=auth(player))
    assert response.status_code == 422 and response.json()["error"] == "not_a_starter"
    assert len(client.get("/collection", headers=auth(player)).json()) == len(STARTERS)


def test_a_second_choice_is_rejected(client):
    player = uuid.uuid4()
    client.post("/collection/starter", json={"monster_id": "mon-001"}, headers=auth(player))
    response = client.post("/collection/starter", json={"monster_id": "mon-003"}, headers=auth(player))
    assert response.status_code == 409 and response.json()["error"] == "starter_already_chosen"
    assert len(client.get("/collection", headers=auth(player)).json()) == len(STARTERS) + 1


def test_a_full_collection_cannot_take_the_starter(client, repo):
    player = uuid.uuid4()
    client.get("/collection", headers=auth(player))
    for _ in range(MAX_COLLECTION - len(STARTERS)):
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
