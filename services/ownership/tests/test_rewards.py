"""Tests for the internal reward endpoint (called by encounter when a player wins)."""

import uuid

import pytest

from fakes import STARTERS
from helpers import make_token


def reward(run_id=None, monster_id="mon-011", hp=0, attack=10, defence=1, gender="female"):
    return {
        "run_id": str(run_id or uuid.uuid4()),
        "monster_id": monster_id,
        "ivs": {"hp": hp, "attack": attack, "defence": defence},
        "gender": gender,
    }


def give(client, player, body):
    return client.post(f"/internal/players/{player}/rewards", json=body)


def collection(client, player):
    headers = {"Authorization": f"Bearer {make_token(sub=player)}"}
    return client.get("/collection", headers=headers).json()


def test_reward_is_added_to_the_collection(client):
    player = uuid.uuid4()
    response = give(client, player, reward())
    assert response.status_code == 201
    body = response.json()
    assert body["monster_id"] == "mon-011"
    assert body["source"] == "encounter"
    assert body["ivs"] == {"hp": 0, "attack": 10, "defence": 1}
    assert body["gender"] == "female"
    owned = [m["owned_id"] for m in collection(client, player)]
    assert body["owned_id"] in owned


def test_new_player_also_gets_the_starters(client):
    player = uuid.uuid4()
    give(client, player, reward())
    ids = sorted(m["monster_id"] for m in collection(client, player))
    assert ids == sorted(STARTERS + ["mon-011"])


def test_same_run_twice_gives_one_monster(client):
    player, body = uuid.uuid4(), reward()
    first = give(client, player, body)
    second = give(client, player, body)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json() == first.json()
    assert len(collection(client, player)) == len(STARTERS) + 1


def test_retry_works_even_if_monsters_is_down(client, monsters):
    player, body = uuid.uuid4(), reward()
    give(client, player, body)
    monsters.fail = True
    assert give(client, player, body).status_code == 200


def test_two_runs_give_two_monsters(client):
    player = uuid.uuid4()
    give(client, player, reward(monster_id="mon-004"))
    give(client, player, reward(monster_id="mon-004"))
    copies = [m for m in collection(client, player) if m["monster_id"] == "mon-004"]
    assert len(copies) == 2


def test_same_run_for_another_player_is_409(client):
    body = reward()
    give(client, uuid.uuid4(), body)
    response = give(client, uuid.uuid4(), body)
    assert response.status_code == 409
    assert response.json()["error"] == "run_already_rewarded"


def test_same_run_with_another_monster_is_409(client):
    player, run_id = uuid.uuid4(), uuid.uuid4()
    give(client, player, reward(run_id=run_id, monster_id="mon-011"))
    response = give(client, player, reward(run_id=run_id, monster_id="mon-012"))
    assert response.status_code == 409


def test_unknown_monster_is_404_and_nothing_is_added(client):
    player = uuid.uuid4()
    response = give(client, player, reward(monster_id="ghostcat"))
    assert response.status_code == 404
    assert response.json()["error"] == "monster_not_found"
    assert all(m["source"] == "starter" for m in collection(client, player))


def test_monsters_down_is_503_and_retry_works(client, monsters):
    player, body = uuid.uuid4(), reward()
    monsters.fail = True
    response = give(client, player, body)
    assert response.status_code == 503
    monsters.fail = False
    assert give(client, player, body).status_code == 201


@pytest.mark.parametrize(
    "change",
    [
        {"run_id": "not-a-uuid"},
        {"monster_id": "BAD ID"},
        {"ivs": {"hp": 11, "attack": 0, "defence": 0}},
        {"ivs": {"hp": -1, "attack": 0, "defence": 0}},
        {"gender": "other"},
        {"extra": "field"},
    ],
)
def test_bad_body_is_400(client, change):
    body = reward()
    body.update(change)
    response = give(client, uuid.uuid4(), body)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_missing_field_is_400(client):
    body = reward()
    del body["gender"]
    assert give(client, uuid.uuid4(), body).status_code == 400


def test_bad_player_id_is_400(client):
    assert client.post("/internal/players/not-a-uuid/rewards", json=reward()).status_code == 400


def test_full_collection_gets_no_reward_but_old_rewards_stay_repeatable(client, repo):
    from app.rules import MAX_COLLECTION
    player = uuid.uuid4()
    first = reward()
    assert give(client, player, first).status_code == 201
    while len(repo.collection(player)) < MAX_COLLECTION:
        repo.add(player, "mon-004")
    refused = give(client, player, reward())
    assert refused.status_code == 409 and refused.json()["error"] == "collection_full"
    assert len(repo.collection(player)) == MAX_COLLECTION
    # asking again for a reward that was already given still answers 200 (idempotent)
    assert give(client, player, first).status_code == 200
