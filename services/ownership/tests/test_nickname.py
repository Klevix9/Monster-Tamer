"""US-13: a player may give their monsters a nickname, and change nothing else."""

import uuid

from helpers import make_token


def auth(player):
    return {"Authorization": f"Bearer {make_token(sub=player)}"}


def first_monster(client, player):
    client.post("/collection/starter", json={"monster_id": "mon-001"}, headers=auth(player))
    return client.get("/collection", headers=auth(player)).json()[0]


def test_a_nickname_is_saved(client):
    player = uuid.uuid4()
    m = first_monster(client, player)
    response = client.patch(f"/collection/{m['owned_id']}", json={"nickname": " Sparky "}, headers=auth(player))
    assert response.status_code == 200 and response.json()["nickname"] == "Sparky"
    assert first_monster(client, player)["nickname"] == "Sparky"
    changed = {k: v for k, v in response.json().items() if k != "nickname"}
    assert changed == {k: v for k, v in m.items() if k != "nickname"}


def test_null_removes_the_nickname(client):
    player = uuid.uuid4()
    m = first_monster(client, player)
    client.patch(f"/collection/{m['owned_id']}", json={"nickname": "Sparky"}, headers=auth(player))
    response = client.patch(f"/collection/{m['owned_id']}", json={"nickname": None}, headers=auth(player))
    assert response.status_code == 200 and response.json()["nickname"] is None


def test_a_nickname_the_rules_do_not_allow_is_rejected(client):
    player = uuid.uuid4()
    m = first_monster(client, player)
    for bad in ["", "   ", "<script>", "x" * 21, "-dash", "émile"]:
        response = client.patch(f"/collection/{m['owned_id']}", json={"nickname": bad}, headers=auth(player))
        assert response.status_code in (400, 422), bad
    assert first_monster(client, player)["nickname"] is None


def test_other_attributes_cannot_be_changed(client):
    player = uuid.uuid4()
    m = first_monster(client, player)
    for body in [{"ivs": {"hp": 10, "attack": 10, "defence": 10}}, {"nickname": "A", "monster_id": "mon-012"}, {}]:
        response = client.patch(f"/collection/{m['owned_id']}", json=body, headers=auth(player))
        assert response.status_code == 400, body
    assert first_monster(client, player) == m


def test_someone_elses_monster_cannot_be_changed(client):
    owner, other = uuid.uuid4(), uuid.uuid4()
    m = first_monster(client, owner)
    response = client.patch(f"/collection/{m['owned_id']}", json={"nickname": "Mine"}, headers=auth(other))
    assert response.status_code == 403 and response.json()["error"] == "forbidden"
    assert first_monster(client, owner)["nickname"] is None


def test_unknown_monster_and_no_login(client):
    player = uuid.uuid4()
    missing = client.patch(f"/collection/{uuid.uuid4()}", json={"nickname": "Ghost"}, headers=auth(player))
    assert missing.status_code == 404 and missing.json()["error"] == "monster_not_found"
    assert client.patch(f"/collection/{uuid.uuid4()}", json={"nickname": "Ghost"}).status_code == 401
