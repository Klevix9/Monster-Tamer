"""US-27: Encounter asks for the active team of a challenged friend."""

import uuid

from helpers import make_token


def auth(player):
    return {"Authorization": f"Bearer {make_token(sub=player)}"}


def test_the_active_team_is_returned_with_ivs(client, repo):
    player = uuid.uuid4()
    repo.add_starters(player)
    owned = [m["owned_id"] for m in client.get("/collection", headers=auth(player)).json()]
    team = client.post("/teams", json={"name": "A", "members": owned[:2]}, headers=auth(player)).json()
    client.post("/teams", json={"name": "B", "members": owned[2:]}, headers=auth(player))
    body = client.get(f"/internal/players/{player}/active-team").json()
    assert body["team_id"] == team["team_id"] and body["valid"] is True
    assert [m["owned_id"] for m in body["members"]] == owned[:2]
    assert body["members"][0]["ivs"] == {"hp": 5, "attack": 5, "defence": 5}


def test_no_active_team_is_404(client):
    response = client.get(f"/internal/players/{uuid.uuid4()}/active-team")
    assert response.status_code == 404 and response.json()["error"] == "team_not_found"


def test_active_team_rejects_malformed_player_id(client):
    response = client.get("/internal/players/not-a-uuid/active-team")
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
