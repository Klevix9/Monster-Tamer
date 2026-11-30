"""401 always comes before 403: first who you are, then what you can do."""

import uuid

import pytest

from helpers import ATTACKER_KEY, make_token


def auth(player=None, key=None):
    return {"Authorization": f"Bearer {make_token(sub=player or uuid.uuid4(), key=key)}"}


def alice_team(client, repo):
    # alice gets the starters and makes a team, returns its id
    alice = uuid.uuid4()
    client.get("/collection", headers=auth(alice))
    owned = repo.collection(alice)[0].owned_id
    body = {"name": "Alice team", "members": [str(owned)]}
    return client.post("/teams", json=body, headers=auth(alice)).json()["team_id"]


def team_requests(team_id):
    body = {"name": "x", "members": [str(uuid.uuid4())]}
    return [
        ("get", f"/teams/{team_id}", None),
        ("put", f"/teams/{team_id}", body),
        ("delete", f"/teams/{team_id}", None),
        ("post", f"/teams/{team_id}/activate", None),
    ]


PLAYER_REQUESTS = [
    ("get", "/collection", None),
    ("get", "/teams", None),
    ("post", "/teams", {"name": "x", "members": []}),
    ("post", "/teams/validate", {"name": "x", "members": []}),
]


def send(client, method, path, body, headers=None):
    if body is None:
        return client.request(method, path, headers=headers)
    return client.request(method, path, json=body, headers=headers)


@pytest.mark.parametrize("method,path,body", PLAYER_REQUESTS)
def test_player_endpoints_need_a_token(client, method, path, body):
    assert send(client, method, path, body).status_code == 401


@pytest.mark.parametrize("method,path,body", PLAYER_REQUESTS)
def test_player_endpoints_refuse_a_fake_token(client, method, path, body):
    response = send(client, method, path, body, auth(key=ATTACKER_KEY))
    assert response.status_code == 401


def test_someone_elses_team_without_token_is_401(client, repo):
    team_id = alice_team(client, repo)
    for method, path, body in team_requests(team_id):
        assert send(client, method, path, body).status_code == 401, (method, path)


def test_someone_elses_team_with_fake_token_is_401(client, repo):
    team_id = alice_team(client, repo)
    for method, path, body in team_requests(team_id):
        response = send(client, method, path, body, auth(key=ATTACKER_KEY))
        assert response.status_code == 401, (method, path)


def test_someone_elses_team_with_my_token_is_403(client, repo):
    team_id = alice_team(client, repo)
    bob = auth()
    for method, path, body in team_requests(team_id):
        response = send(client, method, path, body, bob)
        assert response.status_code == 403, (method, path)
        assert response.json()["error"] == "forbidden"
