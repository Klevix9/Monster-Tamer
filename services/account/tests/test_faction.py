"""US-08: a faction, chosen once and stored with the account."""

from test_main import auth


def test_a_new_player_has_no_faction_and_sees_the_options(client):
    body = client.get("/me/faction", headers=auth(client)).json()
    assert body["faction"] is None
    assert [o["id"] for o in body["options"]] == ["ember-order", "tide-circle", "stone-guard", "dusk-pact"]


def test_choosing_a_faction_stores_it(client):
    headers = auth(client)
    response = client.post("/me/faction", json={"faction": "tide-circle"}, headers=headers)
    assert response.status_code == 200 and response.json()["faction"] == "tide-circle"
    assert client.get("/me/faction", headers=headers).json()["faction"] == "tide-circle"


def test_an_unknown_faction_is_rejected(client):
    headers = auth(client)
    response = client.post("/me/faction", json={"faction": "pirates"}, headers=headers)
    assert response.status_code == 422 and response.json()["error"] == "unknown_faction"
    assert client.get("/me/faction", headers=headers).json()["faction"] is None


def test_a_second_choice_is_rejected(client):
    headers = auth(client)
    client.post("/me/faction", json={"faction": "ember-order"}, headers=headers)
    response = client.post("/me/faction", json={"faction": "dusk-pact"}, headers=headers)
    assert response.status_code == 409 and response.json()["error"] == "faction_already_chosen"
    assert client.get("/me/faction", headers=headers).json()["faction"] == "ember-order"


def test_bad_bodies_and_no_login_are_refused(client):
    headers = auth(client)
    assert client.post("/me/faction", json={"faction": "ember-order", "x": 1}, headers=headers).status_code == 400
    assert client.post("/me/faction", json={}, headers=headers).status_code == 400
    assert client.get("/me/faction").status_code == 401
