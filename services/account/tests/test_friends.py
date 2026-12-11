"""US-26: friend requests, accepting, declining and removing friends."""

PW = "Pikachu@12"


def player(client, name):
    client.post("/auth/register", json={"username": name, "password": PW})
    token = client.post("/auth/login", json={"username": name, "password": PW}).json()["access_token"]
    me = client.get("/me", headers={"Authorization": f"Bearer {token}"}).json()
    return {"Authorization": f"Bearer {token}"}, me["id"]


def names(body, key):
    return [f["username"] for f in body[key]]


def friends_of(client, headers):
    return client.get("/me/friends", headers=headers).json()


def test_request_and_accept_makes_both_friends(client):
    ash, ash_id = player(client, "ash")
    misty, misty_id = player(client, "misty")
    sent = client.post("/me/friends", json={"username": "Misty"}, headers=ash)
    assert sent.status_code == 201 and names(sent.json(), "outgoing") == ["misty"]
    assert names(friends_of(client, misty), "incoming") == ["ash"]

    accepted = client.post(f"/me/friends/{ash_id}/accept", headers=misty)
    assert accepted.status_code == 200 and names(accepted.json(), "friends") == ["ash"]
    assert names(friends_of(client, ash), "friends") == ["misty"]
    assert client.get(f"/internal/players/{ash_id}/friends/{misty_id}").json() == {"friends": True}


def test_a_declined_request_leaves_no_friendship(client):
    ash, ash_id = player(client, "ash")
    misty, misty_id = player(client, "misty")
    client.post("/me/friends", json={"username": "misty"}, headers=ash)
    declined = client.post(f"/me/friends/{ash_id}/decline", headers=misty)
    assert declined.status_code == 200
    for headers in (ash, misty):
        assert friends_of(client, headers) == {"friends": [], "incoming": [], "outgoing": []}
    assert client.get(f"/internal/players/{ash_id}/friends/{misty_id}").json() == {"friends": False}


def test_a_request_to_myself_or_to_a_friend_is_rejected(client):
    ash, _ = player(client, "ash")
    misty, _ = player(client, "misty")
    me = client.post("/me/friends", json={"username": "ash"}, headers=ash)
    assert me.status_code == 422 and me.json()["error"] == "cannot_befriend_yourself"
    client.post("/me/friends", json={"username": "misty"}, headers=ash)
    again = client.post("/me/friends", json={"username": "misty"}, headers=ash)
    assert again.status_code == 409 and again.json()["error"] == "already_requested"
    client.post("/me/friends", json={"username": "ash"}, headers=misty)  # asking back = accepting
    friends = client.post("/me/friends", json={"username": "misty"}, headers=ash)
    assert friends.status_code == 409 and friends.json()["error"] == "already_friends"


def test_asking_someone_who_asked_me_makes_us_friends(client):
    ash, _ = player(client, "ash")
    misty, _ = player(client, "misty")
    client.post("/me/friends", json={"username": "misty"}, headers=ash)
    both = client.post("/me/friends", json={"username": "ash"}, headers=misty)
    assert both.status_code == 200 and names(both.json(), "friends") == ["ash"]


def test_removing_a_friend_removes_it_for_both(client):
    ash, ash_id = player(client, "ash")
    misty, misty_id = player(client, "misty")
    client.post("/me/friends", json={"username": "misty"}, headers=ash)
    client.post(f"/me/friends/{ash_id}/accept", headers=misty)
    assert client.delete(f"/me/friends/{ash_id}", headers=misty).status_code == 204
    assert friends_of(client, ash)["friends"] == [] and friends_of(client, misty)["friends"] == []
    assert client.delete(f"/me/friends/{ash_id}", headers=misty).status_code == 404


def test_i_cannot_accept_or_decline_my_own_request(client):
    ash, _ = player(client, "ash")
    _, misty_id = player(client, "misty")
    client.post("/me/friends", json={"username": "misty"}, headers=ash)
    assert client.post(f"/me/friends/{misty_id}/accept", headers=ash).status_code == 404
    assert client.post(f"/me/friends/{misty_id}/decline", headers=ash).status_code == 404
    # but I can cancel it
    assert client.delete(f"/me/friends/{misty_id}", headers=ash).status_code == 204
    assert friends_of(client, ash)["outgoing"] == []


def test_unknown_players_bad_bodies_and_no_login(client):
    ash, _ = player(client, "ash")
    unknown = client.post("/me/friends", json={"username": "nobody"}, headers=ash)
    assert unknown.status_code == 404 and unknown.json()["error"] == "player_not_found"
    assert client.post("/me/friends", json={"username": "a b"}, headers=ash).status_code == 400
    assert client.post("/me/friends", json={"username": "misty", "x": 1}, headers=ash).status_code == 400
    assert client.post("/me/friends/not-a-uuid/accept", headers=ash).status_code == 400
    assert client.get("/me/friends").status_code == 401


def test_internal_friend_check_rejects_malformed_ids(client):
    response = client.get("/internal/players/not-a-uuid/friends/not-a-uuid")
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
