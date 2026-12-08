"""Unit tests of the historian endpoints (US-23, US-24, and the internal write from Encounter)."""

import copy
import uuid

import pytest

from helpers import make_token

PLAYER = uuid.uuid4()
OTHER = uuid.uuid4()


def headers(player=PLAYER):
    return {"Authorization": f"Bearer {make_token(player)}"}


def entry(player=PLAYER, ended="2026-12-01T12:05:00+00:00", status="success", **overrides):
    data = {
        "run_id": str(uuid.uuid4()),
        "player_id": str(player),
        "encounter_id": "dusk-hunt",
        "encounter_name": "Dusk hunt",
        "status": status,
        "team": [{"owned_id": str(uuid.uuid4()), "monster_id": "mon-001", "elements": ["fire"],
                  "ivs": {"hp": 4, "attack": 2, "defence": 1},
                  "stats": {"hp": 64, "attack": 72, "defence": 41}}],
        "wild": {"monster_id": "mon-011", "elements": ["dark"], "enemy_scale": 1.5,
                 "stats": {"hp": 98, "attack": 135, "defence": 75}},
        "outcome": {"seed": "a1b2c3d4e5f60718", "won": True, "rounds": 9, "wild_hp_left": 0, "team_defeated": 2},
        "reward_monster_id": "mon-011",
        "started_at": "2026-12-01T12:00:00+00:00",
        "ended_at": ended,
    }
    data.update(overrides)
    return data


def record(client, data):
    return client.post("/internal/history", json=data)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


# --- internal write (Encounter) --------------------------------------------

def test_record_creates_then_repeats_without_change(client, repo):
    data = entry()
    assert record(client, data).status_code == 201
    again = record(client, data)
    assert again.status_code == 200
    assert len(repo.entries) == 1


def test_same_data_in_another_time_zone_notation_is_still_the_same_entry(client):
    data = entry()
    assert record(client, data).status_code == 201
    other = copy.deepcopy(data)
    other["ended_at"] = "2026-12-01T13:05:00+01:00"  # the same moment
    other["started_at"] = "2026-12-01T12:00:00Z"
    assert record(client, other).status_code == 200


def test_a_recorded_result_can_never_be_changed(client):
    data = entry()
    record(client, data)
    changed = {**data, "status": "failure", "reward_monster_id": None}
    response = record(client, changed)
    assert response.status_code == 409 and response.json()["error"] == "conflict"
    assert client.get(f"/history/{data['run_id']}", headers=headers()).json()["status"] == "success"


@pytest.mark.parametrize("change", [
    {"status": "won"}, {"team": []}, {"run_id": "nope"}, {"player_id": "nope"}, {"encounter_id": "BAD ID"},
    {"extra": 1}, {"started_at": "2026-12-01T12:00:00"}, {"reward_monster_id": "../x"},
    {"outcome": {"seed": "x", "won": True, "rounds": 9, "wild_hp_left": 0, "team_defeated": 2}},
    {"encounter_name": ""},
])
def test_record_rejects_bad_entries(client, repo, change):
    response = record(client, {**entry(), **change})
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"
    assert repo.entries == {}


def test_record_rejects_missing_fields_and_garbage(client):
    data = entry()
    del data["wild"]
    assert record(client, data).status_code == 400
    assert client.post("/internal/history", content=b"{not json").status_code == 400


def test_expired_and_abandoned_runs_have_no_outcome(client):
    assert record(client, entry(status="expired", outcome=None, reward_monster_id=None)).status_code == 201
    assert record(client, entry(status="abandoned", outcome=None, reward_monster_id=None)).status_code == 201


# --- US-23: list my history ------------------------------------------------

def test_list_is_newest_first_and_only_mine(client):
    old = entry(ended="2026-12-01T10:00:00+00:00")
    new = entry(ended="2026-12-01T11:00:00+00:00", status="failure", reward_monster_id=None)
    theirs = entry(player=OTHER)
    for e in (old, new, theirs):
        record(client, e)
    body = client.get("/history", headers=headers()).json()
    assert [e["run_id"] for e in body] == [new["run_id"], old["run_id"]]
    assert set(body[0]) == {"run_id", "encounter_id", "encounter_name", "status", "ended_at", "reward_monster_id"}
    assert body[1]["reward_monster_id"] == "mon-011" and body[0]["reward_monster_id"] is None


def test_list_is_empty_for_a_new_player(client):
    record(client, entry(player=OTHER))
    response = client.get("/history", headers=headers())
    assert response.status_code == 200 and response.json() == []


def test_list_paging(client):
    for minute in range(5):
        record(client, entry(ended=f"2026-12-01T12:0{minute}:00+00:00"))
    assert len(client.get("/history", params={"limit": 2}, headers=headers()).json()) == 2
    assert len(client.get("/history", params={"limit": 2, "offset": 4}, headers=headers()).json()) == 1
    assert client.get("/history", params={"offset": 9}, headers=headers()).json() == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"limit": "x"}, {"offset": -1}])
def test_list_rejects_bad_paging(client, params):
    response = client.get("/history", params=params, headers=headers())
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"


# --- US-24: one entry ------------------------------------------------------

def test_get_one_entry_with_the_team_as_it_was(client):
    data = entry()
    record(client, data)
    response = client.get(f"/history/{data['run_id']}", headers=headers())
    assert response.status_code == 200
    body = response.json()
    assert body["team"][0]["stats"] == {"hp": 64, "attack": 72, "defence": 41}
    assert body["outcome"]["seed"] == "a1b2c3d4e5f60718" and body["reward_monster_id"] == "mon-011"
    assert body["wild"]["enemy_scale"] == 1.5


def test_get_entry_of_another_player_is_403(client):
    data = entry(player=OTHER)
    record(client, data)
    assert client.get(f"/history/{data['run_id']}", headers=headers()).status_code == 403


def test_get_unknown_entry_is_404_and_bad_id_is_400(client):
    assert client.get(f"/history/{uuid.uuid4()}", headers=headers()).status_code == 404
    assert client.get("/history/not-a-uuid", headers=headers()).status_code == 400


@pytest.mark.parametrize("path", ["/history", f"/history/{uuid.uuid4()}"])
def test_reading_needs_a_valid_token(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get(path, headers={"Authorization": f"Bearer {make_token(PLAYER, exp=1)}"}).status_code == 401


def test_a_turn_based_entry_keeps_speed_moves_and_the_chosen_moves(client):
    # US-22: the actions the player chose are part of the result
    data = entry()
    data["team"][0]["stats"]["speed"] = 75
    data["team"][0]["moves"] = ["strike", "spark-burst", "blaze-lunge", "rush"]
    data["wild"]["stats"]["speed"] = 120
    data["wild"]["moves"] = ["rush", "shade-claw", "night-bite", "void-pulse"]
    data["outcome"]["moves"] = ["blaze-lunge", "rush", "strike"]
    assert record(client, data).status_code == 201
    body = client.get(f"/history/{data['run_id']}", headers=headers()).json()
    assert body["outcome"]["moves"] == ["blaze-lunge", "rush", "strike"]
    assert body["team"][0]["moves"][1] == "spark-burst" and body["wild"]["stats"]["speed"] == 120


@pytest.mark.parametrize("change", [
    {"moves": ["BAD MOVE"]}, {"moves": ["strike"] * 51},
])
def test_bad_chosen_moves_are_refused(client, change):
    data = entry()
    data["outcome"] = {**data["outcome"], **change}
    assert record(client, data).status_code == 400
