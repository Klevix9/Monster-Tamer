"""Tests for the team endpoints."""

import uuid

from helpers import make_token


def auth(player):
    return {"Authorization": f"Bearer {make_token(sub=player)}"}


def new_player(client, repo):
    # a player who owns the 3 starter species, returns (player, list of owned ids)
    player = uuid.uuid4()
    client.get("/collection", headers=auth(player))
    repo.add_starters(player)
    return player, [m.owned_id for m in repo.collection(player)]


def team_body(members, name="My team"):
    return {"name": name, "members": [str(m) for m in members]}


def create(client, player, members, name="My team"):
    return client.post("/teams", json=team_body(members, name), headers=auth(player))


# create

def test_create_team(client, repo):
    player, owned = new_player(client, repo)
    response = create(client, player, owned[:2])
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "My team"
    assert [m["owned_id"] for m in body["members"]] == [str(i) for i in owned[:2]]
    assert body["members"][0]["monster_id"] == "mon-001"
    assert body["active"] is True


def test_create_team_without_token_is_401(client):
    response = client.post("/teams", json=team_body([uuid.uuid4()]))
    assert response.status_code == 401


def test_empty_team_is_422(client, repo):
    player, _ = new_player(client, repo)
    response = create(client, player, [])
    assert response.status_code == 422
    assert response.json()["valid"] is False
    assert [v["rule"] for v in response.json()["violations"]] == ["team_size"]


def test_five_monsters_is_422(client, repo):
    player, owned = new_player(client, repo)
    owned += [repo.add(player, "mon-004"), repo.add(player, "mon-005")]
    response = create(client, player, owned[:5])
    assert response.status_code == 422
    assert [v["rule"] for v in response.json()["violations"]] == ["team_size"]


def test_monster_of_another_player_is_not_owned(client, repo):
    alice, alice_owned = new_player(client, repo)
    bob, bob_owned = new_player(client, repo)
    response = create(client, alice, [alice_owned[0], bob_owned[0]])
    assert response.status_code == 422
    assert [v["rule"] for v in response.json()["violations"]] == ["not_owned"]


def test_same_monster_twice_is_422(client, repo):
    player, owned = new_player(client, repo)
    response = create(client, player, [owned[0], owned[0]])
    assert response.status_code == 422
    assert [v["rule"] for v in response.json()["violations"]] == ["duplicate_member"]


def test_two_of_the_same_species_is_allowed(client, repo):
    player, _ = new_player(client, repo)
    copies = [repo.add(player, "mon-004"), repo.add(player, "mon-004")]
    assert create(client, player, copies).status_code == 201


def test_all_broken_rules_are_listed(client, repo):
    player, owned = new_player(client, repo)
    members = [owned[0], owned[0]] + [uuid.uuid4() for _ in range(4)]
    response = create(client, player, members)
    assert response.status_code == 422
    rules = {v["rule"] for v in response.json()["violations"]}
    assert rules == {"team_size", "duplicate_member", "not_owned"}


def test_bad_body_is_400(client, repo):
    player, _ = new_player(client, repo)
    response = client.post("/teams", json={"name": "", "members": "x"}, headers=auth(player))
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_fourth_team_is_409(client, repo):
    player, owned = new_player(client, repo)
    for i in range(3):
        assert create(client, player, [owned[i]], f"Team {i}").status_code == 201
    response = create(client, player, [owned[0]], "One too many")
    assert response.status_code == 409
    assert response.json()["error"] == "too_many_teams"


def test_only_first_team_is_active(client, repo):
    player, owned = new_player(client, repo)
    create(client, player, [owned[0]], "First")
    second = create(client, player, [owned[1]], "Second").json()
    assert second["active"] is False


# list and get

def test_list_shows_only_my_teams(client, repo):
    alice, alice_owned = new_player(client, repo)
    bob, bob_owned = new_player(client, repo)
    create(client, alice, [alice_owned[0]], "Alice team")
    create(client, bob, [bob_owned[0]], "Bob team")

    names = [t["name"] for t in client.get("/teams", headers=auth(alice)).json()]
    assert names == ["Alice team"]


def test_get_my_team(client, repo):
    player, owned = new_player(client, repo)
    team = create(client, player, [owned[0]]).json()
    response = client.get(f"/teams/{team['team_id']}", headers=auth(player))
    assert response.status_code == 200
    assert response.json() == team


def test_get_team_of_another_player_is_403(client, repo):
    alice, alice_owned = new_player(client, repo)
    bob, _ = new_player(client, repo)
    team = create(client, alice, [alice_owned[0]]).json()
    response = client.get(f"/teams/{team['team_id']}", headers=auth(bob))
    assert response.status_code == 403
    assert response.json()["error"] == "forbidden"


def test_get_unknown_team_is_404(client, repo):
    player, _ = new_player(client, repo)
    response = client.get(f"/teams/{uuid.uuid4()}", headers=auth(player))
    assert response.status_code == 404
    assert response.json()["error"] == "team_not_found"


def test_get_team_with_bad_id_is_400(client, repo):
    player, _ = new_player(client, repo)
    assert client.get("/teams/not-a-uuid", headers=auth(player)).status_code == 400


def test_get_team_without_token_is_401_even_if_it_exists(client, repo):
    player, owned = new_player(client, repo)
    team = create(client, player, [owned[0]]).json()
    assert client.get(f"/teams/{team['team_id']}").status_code == 401


# edit

def test_edit_team(client, repo):
    player, owned = new_player(client, repo)
    team = create(client, player, [owned[0]]).json()
    response = client.put(
        f"/teams/{team['team_id']}", json=team_body([owned[1], owned[2]], "New name"),
        headers=auth(player),
    )
    assert response.status_code == 200
    assert response.json()["name"] == "New name"
    assert [m["owned_id"] for m in response.json()["members"]] == [str(owned[1]), str(owned[2])]


def test_invalid_edit_keeps_the_old_team(client, repo):
    player, owned = new_player(client, repo)
    team = create(client, player, [owned[0]]).json()
    response = client.put(
        f"/teams/{team['team_id']}", json=team_body([uuid.uuid4()]), headers=auth(player),
    )
    assert response.status_code == 422
    after = client.get(f"/teams/{team['team_id']}", headers=auth(player)).json()
    assert after == team


def test_edit_team_of_another_player_is_403(client, repo):
    alice, alice_owned = new_player(client, repo)
    bob, bob_owned = new_player(client, repo)
    team = create(client, alice, [alice_owned[0]]).json()
    response = client.put(
        f"/teams/{team['team_id']}", json=team_body([bob_owned[0]]), headers=auth(bob),
    )
    assert response.status_code == 403


# delete

def test_delete_team(client, repo):
    player, owned = new_player(client, repo)
    team = create(client, player, [owned[0]]).json()
    assert client.delete(f"/teams/{team['team_id']}", headers=auth(player)).status_code == 204
    assert client.get(f"/teams/{team['team_id']}", headers=auth(player)).status_code == 404


def test_delete_team_of_another_player_is_403(client, repo):
    alice, alice_owned = new_player(client, repo)
    bob, _ = new_player(client, repo)
    team = create(client, alice, [alice_owned[0]]).json()
    assert client.delete(f"/teams/{team['team_id']}", headers=auth(bob)).status_code == 403
    assert client.get(f"/teams/{team['team_id']}", headers=auth(alice)).status_code == 200


def test_deleting_the_active_team_makes_the_oldest_other_active(client, repo):
    player, owned = new_player(client, repo)
    first = create(client, player, [owned[0]], "First").json()
    second = create(client, player, [owned[1]], "Second").json()
    create(client, player, [owned[2]], "Third")

    client.delete(f"/teams/{first['team_id']}", headers=auth(player))
    teams = client.get("/teams", headers=auth(player)).json()
    active = [t["team_id"] for t in teams if t["active"]]
    assert active == [second["team_id"]]


# active team

def test_activate_team(client, repo):
    player, owned = new_player(client, repo)
    create(client, player, [owned[0]], "First")
    second = create(client, player, [owned[1]], "Second").json()

    response = client.post(f"/teams/{second['team_id']}/activate", headers=auth(player))
    assert response.status_code == 200
    assert response.json()["active"] is True
    teams = client.get("/teams", headers=auth(player)).json()
    assert [t["name"] for t in teams if t["active"]] == ["Second"]


def test_activate_team_of_another_player_is_403(client, repo):
    alice, alice_owned = new_player(client, repo)
    bob, _ = new_player(client, repo)
    team = create(client, alice, [alice_owned[0]]).json()
    response = client.post(f"/teams/{team['team_id']}/activate", headers=auth(bob))
    assert response.status_code == 403


# validate

def test_validate_valid_team(client, repo):
    player, owned = new_player(client, repo)
    response = client.post("/teams/validate", json=team_body(owned[:2]), headers=auth(player))
    assert response.status_code == 200
    assert response.json() == {"valid": True, "violations": []}


def test_validate_invalid_team_lists_reasons_and_saves_nothing(client, repo):
    player, owned = new_player(client, repo)
    members = [owned[0], owned[0], uuid.uuid4()]
    response = client.post("/teams/validate", json=team_body(members), headers=auth(player))
    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is False
    assert {v["rule"] for v in body["violations"]} == {"duplicate_member", "not_owned"}
    assert all(v["message"] for v in body["violations"])
    assert client.get("/teams", headers=auth(player)).json() == []


def test_validate_without_token_is_401(client):
    assert client.post("/teams/validate", json=team_body([uuid.uuid4()])).status_code == 401


# internal team check (used by encounter)

def test_internal_team_check(client, repo):
    player, owned = new_player(client, repo)
    team = create(client, player, owned[:2]).json()
    response = client.get(f"/internal/players/{player}/teams/{team['team_id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True
    assert body["player_id"] == str(player)
    # same members in the same order, now with the IVs and gender encounter needs
    assert [(m["owned_id"], m["monster_id"]) for m in body["members"]] == \
        [(m["owned_id"], m["monster_id"]) for m in team["members"]]
    for member in body["members"]:
        assert set(member["ivs"]) == {"hp", "attack", "defence"}
        assert all(0 <= v <= 10 for v in member["ivs"].values())
        assert member["gender"] in ("male", "female")


def test_internal_team_check_wrong_player_is_403(client, repo):
    alice, alice_owned = new_player(client, repo)
    bob, _ = new_player(client, repo)
    team = create(client, alice, [alice_owned[0]]).json()
    response = client.get(f"/internal/players/{bob}/teams/{team['team_id']}")
    assert response.status_code == 403
