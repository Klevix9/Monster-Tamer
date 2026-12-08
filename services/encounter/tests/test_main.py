"""Unit tests of the encounter endpoints (US-17 to US-21), with fake database and services."""

import uuid

import pytest

from helpers import DROP, make_token

PLAYER = uuid.uuid4()
OTHER = uuid.uuid4()
# the worked example of docs/EncounterRules.md section 9
EXAMPLE_TEAM = ["mon-001", "mon-002", "mon-003"]
EXAMPLE_IVS = [(4, 2, 1), (1, 6, 3), (7, 0, 5)]
WIN_SEED, LOSE_SEED = "a1b2c3d4e5f60004", "0000000000000005"


def headers(player=PLAYER):
    return {"Authorization": f"Bearer {make_token(player)}"}


def start(client, world, encounter="dusk-hunt", player=PLAYER, team=EXAMPLE_TEAM, ivs=EXAMPLE_IVS):
    team_id = world.ownership.add_team(player, team, ivs)
    return client.post(f"/encounters/{encounter}/runs", json={"team_id": str(team_id)}, headers=headers(player))


def play(client, world, seed, monkeypatch, **kw):
    monkeypatch.setattr("app.battle.new_seed", lambda: seed)
    run = start(client, world, **kw).json()
    return client.post(f"/runs/{run['run_id']}/resolve", headers=headers(kw.get("player", PLAYER)))


# --- US-17: list encounters ------------------------------------------------

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_list_encounters(client):
    response = client.get("/encounters", headers=headers())
    assert response.status_code == 200
    body = response.json()
    assert len(body) >= 5
    first = body[0]
    assert {"encounter_id", "name", "description", "difficulty", "enemy_scale", "wild_monster_id",
            "reward_monster_id", "max_team_size", "available"} <= first.keys()
    assert {e["difficulty"] for e in body} <= {"easy", "medium", "hard", "boss"}
    assert all(e["reward_monster_id"] == e["wild_monster_id"] for e in body)  # the reward is the wild monster


def test_get_one_encounter_and_unknown_ones(client):
    ok = client.get("/encounters/dusk-hunt", headers=headers())
    assert ok.status_code == 200 and ok.json()["enemy_scale"] == 1.5 and ok.json()["wild_monster_id"] == "mon-011"
    missing = client.get("/encounters/nope", headers=headers())
    assert missing.status_code == 404 and missing.json()["error"] == "encounter_not_found"
    bad = client.get("/encounters/BAD_ID!", headers=headers())
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_request"


@pytest.mark.parametrize("path", ["/encounters", "/encounters/dusk-hunt", f"/runs/{uuid.uuid4()}"])
def test_endpoints_need_a_token(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer garbage"}).status_code == 401
    expired = make_token(PLAYER, exp=1)
    assert client.get(path, headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    assert client.get(path, headers={"Authorization": f"Bearer {make_token(sub=DROP)}"}).status_code == 401


# --- US-18: start a run ----------------------------------------------------

def test_start_run_takes_a_snapshot_with_final_stats(client, world):
    response = start(client, world)
    assert response.status_code == 201
    run = response.json()
    assert run["status"] == "in_progress" and run["encounter_name"] == "Dusk hunt"
    assert run["outcome"] is None and run["reward"] is None and run["ended_at"] is None
    # species stat + IV: Flameling 60/70/40 + 4/2/1 = 64/72/41
    assert run["team"][0]["stats"] == {"hp": 64, "attack": 72, "defence": 41, "speed": 75}
    assert run["team"][0]["moves"] == ["strike", "spark-burst", "blaze-lunge", "rush"]
    assert [m["monster_id"] for m in run["team"]] == EXAMPLE_TEAM
    # the wild monster is scaled by the difficulty: 65 x 1.5 = 97.5 -> 98
    assert run["wild"]["stats"] == {"hp": 98, "attack": 135, "defence": 75, "speed": 120}
    assert run["expires_at"] > run["started_at"]
    uuid.UUID(run["run_id"])


def test_start_run_unknown_encounter_is_404(client, world):
    team_id = world.ownership.add_team(PLAYER, ["mon-001"])
    response = client.post("/encounters/nope/runs", json={"team_id": str(team_id)}, headers=headers())
    assert response.status_code == 404 and response.json()["error"] == "encounter_not_found"


def test_start_run_unknown_team_is_404(client):
    response = client.post("/encounters/dusk-hunt/runs", json={"team_id": str(uuid.uuid4())}, headers=headers())
    assert response.status_code == 404 and response.json()["error"] == "team_not_found"


def test_start_run_with_someone_elses_team_is_403(client, world):
    team_id = world.ownership.add_team(OTHER, ["mon-001"])
    response = client.post("/encounters/dusk-hunt/runs", json={"team_id": str(team_id)}, headers=headers())
    assert response.status_code == 403 and response.json()["error"] == "forbidden"


def test_start_run_with_an_invalid_team_is_422(client, world):
    team_id = world.ownership.add_team(
        PLAYER, ["mon-001"], valid=False, violations=[{"rule": "team_size", "message": "A team has 1 to 4 monsters."}])
    response = client.post("/encounters/dusk-hunt/runs", json={"team_id": str(team_id)}, headers=headers())
    assert response.status_code == 422
    assert response.json()["error"] == "invalid_team" and "1 to 4" in response.json()["message"]


def test_start_run_too_many_monsters_is_422(client, world):
    team_id = world.ownership.add_team(PLAYER, ["mon-001"] * 5)
    response = client.post("/encounters/dusk-hunt/runs", json={"team_id": str(team_id)}, headers=headers())
    assert response.status_code == 422


@pytest.mark.parametrize("body", [{}, {"team_id": "not-a-uuid"}, {"team_id": None},
                                  {"team_id": str(uuid.uuid4()), "outcome": "win"}])
def test_start_run_malformed_body_is_400(client, body):
    response = client.post("/encounters/dusk-hunt/runs", json=body, headers=headers())
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"


def test_start_run_needs_a_token(client, world):
    team_id = world.ownership.add_team(PLAYER, ["mon-001"])
    assert client.post("/encounters/dusk-hunt/runs", json={"team_id": str(team_id)}).status_code == 401


def test_only_one_run_in_progress_per_player(client, world):
    assert start(client, world).status_code == 201
    second = start(client, world)
    assert second.status_code == 409 and second.json()["error"] == "run_in_progress"
    assert start(client, world, player=OTHER).status_code == 201  # another player is not blocked


def test_start_run_when_a_service_is_down_is_503_and_starts_nothing(client, world, repo):
    world.ownership.down = True
    assert start(client, world).status_code == 503
    world.ownership.down = False
    world.monsters.down = True
    assert start(client, world).status_code == 503
    assert repo.runs == {}


def test_changing_the_team_later_does_not_change_the_run(client, world):
    run = start(client, world).json()
    for team_id, (owner, members, *_rest) in world.ownership.teams.items():
        members[0]["monster_id"] = "mon-004"  # the team is edited after the run started
    again = client.get(f"/runs/{run['run_id']}", headers=headers()).json()
    assert again["team"] == run["team"]


# --- US-19 / US-20: resolve ------------------------------------------------

def test_resolve_win_gives_outcome_reward_and_history(client, world, monkeypatch):
    response = play(client, world, WIN_SEED, monkeypatch)
    assert response.status_code == 200
    run = response.json()
    assert run["status"] == "success" and run["ended_at"]
    assert run["outcome"] == {"seed": WIN_SEED, "won": True, "rounds": 6, "wild_hp_left": 0, "team_defeated": 1,
                              "moves": ["blaze-lunge"] * 4 + ["riptide"] * 2}
    assert run["reward"]["monster_id"] == "mon-011" and run["reward"]["status"] == "granted"
    # Ownership got the reward with the IVs from the seed (EncounterRules section 7)
    given = world.ownership.rewards[uuid.UUID(run["run_id"])]
    assert given["ivs"] == {"hp": 6, "attack": 3, "defence": 5} and given["gender"] == "female"
    assert run["reward"]["owned_id"] == given["owned_id"]
    # Historian got the entry
    entry = world.historian.entries[run["run_id"]]
    assert entry["status"] == "success" and entry["reward_monster_id"] == "mon-011"
    assert entry["player_id"] == str(PLAYER) and entry["encounter_name"] == "Dusk hunt"
    assert entry["team"] == run["team"] and entry["outcome"]["seed"] == WIN_SEED


def test_resolve_loss_has_no_reward(client, world, monkeypatch):
    run = play(client, world, LOSE_SEED, monkeypatch).json()
    assert run["status"] == "failure" and run["reward"] is None
    assert run["outcome"]["won"] is False and run["outcome"]["wild_hp_left"] == 58
    assert world.ownership.rewards == {} and world.ownership.reward_calls == 0
    entry = world.historian.entries[run["run_id"]]
    assert entry["status"] == "failure" and entry["reward_monster_id"] is None


def test_the_player_can_start_again_after_resolving(client, world, monkeypatch):
    play(client, world, LOSE_SEED, monkeypatch)
    assert start(client, world).status_code == 201


@pytest.mark.parametrize("body", [{"outcome": "success"}, {"reward": "mon-012"}, {"stats": {"hp": 9999}}])
def test_resolve_rejects_any_body_and_changes_nothing(client, world, body):
    run = start(client, world).json()
    response = client.post(f"/runs/{run['run_id']}/resolve", json=body, headers=headers())
    assert response.status_code == 400 and response.json()["error"] == "body_not_allowed"
    after = client.get(f"/runs/{run['run_id']}", headers=headers()).json()
    assert after["status"] == "in_progress" and after["outcome"] is None
    assert world.historian.entries == {} and world.ownership.rewards == {}


def test_resolve_twice_is_409_and_the_result_does_not_change(client, world, monkeypatch):
    first = play(client, world, WIN_SEED, monkeypatch).json()
    second = client.post(f"/runs/{first['run_id']}/resolve", headers=headers())
    assert second.status_code == 409 and second.json()["error"] == "run_already_ended"
    assert client.get(f"/runs/{first['run_id']}", headers=headers()).json() == first
    assert len(world.ownership.rewards) == 1  # the reward is given only once


def test_resolve_someone_elses_run_is_403_and_unknown_is_404(client, world):
    run = start(client, world).json()
    assert client.post(f"/runs/{run['run_id']}/resolve", headers=headers(OTHER)).status_code == 403
    assert client.get(f"/runs/{run['run_id']}", headers=headers(OTHER)).status_code == 403
    missing = client.post(f"/runs/{uuid.uuid4()}/resolve", headers=headers())
    assert missing.status_code == 404 and missing.json()["error"] == "run_not_found"
    assert client.post("/runs/not-a-uuid/resolve", headers=headers()).status_code == 400
    assert client.post(f"/runs/{run['run_id']}/resolve").status_code == 401


def test_get_run_shows_progress_and_result(client, world, monkeypatch):
    run = start(client, world).json()
    assert client.get(f"/runs/{run['run_id']}", headers=headers()).json()["status"] == "in_progress"
    resolved = client.post(f"/runs/{run['run_id']}/resolve", headers=headers()).json()
    assert client.get(f"/runs/{run['run_id']}", headers=headers()).json() == resolved


def test_a_real_random_seed_gives_a_valid_outcome(client, world):
    run = start(client, world).json()
    resolved = client.post(f"/runs/{run['run_id']}/resolve", headers=headers()).json()
    assert resolved["status"] in ("success", "failure")
    assert len(resolved["outcome"]["seed"]) == 16 and 1 <= resolved["outcome"]["rounds"] <= 50


# --- the 10 minute limit ---------------------------------------------------

def test_resolve_after_ten_minutes_is_expired_and_loses_nothing(client, world, clock):
    run = start(client, world).json()
    clock.advance(minutes=11)
    response = client.post(f"/runs/{run['run_id']}/resolve", headers=headers())
    assert response.status_code == 409 and response.json()["error"] == "run_expired"
    after = client.get(f"/runs/{run['run_id']}", headers=headers()).json()
    assert after["status"] == "expired" and after["reward"] is None
    assert world.historian.entries[run["run_id"]]["status"] == "expired"  # still recorded in the history
    assert start(client, world).status_code == 201  # and the player can play again


def test_resolve_just_before_the_limit_still_works(client, world, clock):
    run = start(client, world).json()
    clock.advance(minutes=9, seconds=59)
    assert client.post(f"/runs/{run['run_id']}/resolve", headers=headers()).status_code == 200


def test_starting_a_run_expires_an_overdue_one(client, world, clock):
    first = start(client, world).json()
    clock.advance(minutes=10)
    assert start(client, world).status_code == 201
    assert client.get(f"/runs/{first['run_id']}", headers=headers()).json()["status"] == "expired"


# --- durable completion: the result is kept even if the other services fail -

def test_result_is_kept_and_reward_retried_when_ownership_is_down(client, world, monkeypatch, repo):
    monkeypatch.setattr("app.battle.new_seed", lambda: WIN_SEED)
    started = start(client, world).json()
    world.ownership.down = True  # goes down after the run started, before it is resolved
    run = client.post(f"/runs/{started['run_id']}/resolve", headers=headers()).json()
    assert run["status"] == "success"  # the result is saved whatever happens
    assert run["reward"] == {"monster_id": "mon-011", "owned_id": None, "status": "pending"}
    assert world.historian.entries == {}  # the history waits so it can include the reward
    world.ownership.down = False
    from app.main import deliver
    deliver(repo, world, repo.get_run(uuid.UUID(run["run_id"])))  # what the retry loop does
    later = client.get(f"/runs/{run['run_id']}", headers=headers()).json()
    assert later["reward"]["status"] == "granted" and later["outcome"] == run["outcome"]
    assert world.historian.entries[run["run_id"]]["reward_monster_id"] == "mon-011"


def test_get_run_also_retries_a_pending_delivery(client, world, monkeypatch):
    monkeypatch.setattr("app.battle.new_seed", lambda: LOSE_SEED)
    started = start(client, world).json()
    world.historian.down = True
    run = client.post(f"/runs/{started['run_id']}/resolve", headers=headers()).json()
    assert run["status"] == "failure" and world.historian.entries == {}
    world.historian.down = False
    client.get(f"/runs/{run['run_id']}", headers=headers())
    assert run["run_id"] in world.historian.entries


def test_delivery_is_idempotent(client, world, monkeypatch, repo):
    run = play(client, world, WIN_SEED, monkeypatch).json()
    from app.main import deliver
    for _ in range(3):
        deliver(repo, world, repo.get_run(uuid.UUID(run["run_id"])))
    assert len(world.ownership.rewards) == 1 and len(world.historian.entries) == 1


def test_a_refused_reward_is_not_retried_forever(client, world, monkeypatch, repo):
    world.ownership.refuse = True
    run = play(client, world, WIN_SEED, monkeypatch).json()
    assert run["reward"] is None  # nothing was granted
    assert world.historian.entries[run["run_id"]]["reward_monster_id"] is None
    assert repo.pending(10) == []


# --- US-21 abandon (optional) ----------------------------------------------

def test_abandon_ends_the_run_without_reward(client, world):
    run = start(client, world).json()
    response = client.post(f"/runs/{run['run_id']}/abandon", headers=headers())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "abandoned" and body["reward"] is None and body["outcome"] is None
    assert world.historian.entries[run["run_id"]]["status"] == "abandoned"
    assert client.post(f"/runs/{run['run_id']}/resolve", headers=headers()).status_code == 409
    assert start(client, world).status_code == 201


def test_abandon_errors(client, world):
    run = start(client, world).json()
    assert client.post(f"/runs/{run['run_id']}/abandon", headers=headers(OTHER)).status_code == 403
    assert client.post(f"/runs/{uuid.uuid4()}/abandon", headers=headers()).status_code == 404
    assert client.post(f"/runs/{run['run_id']}/abandon").status_code == 401
    client.post(f"/runs/{run['run_id']}/abandon", headers=headers())
    assert client.post(f"/runs/{run['run_id']}/abandon", headers=headers()).status_code == 409


# --- US-22: choose a move each turn ----------------------------------------

def turn(client, run_id, move_id, player=PLAYER):
    return client.post(f"/runs/{run_id}/turns", json={"move_id": move_id}, headers=headers(player))


def test_a_new_run_shows_the_battle_without_the_seed(client, world):
    run = start(client, world).json()
    b = run["battle"]
    assert b["turn"] == 0 and b["active"] == 0 and b["max_turns"] == 50 and b["player_moves"] == []
    assert b["wild"] == {"monster_id": "mon-011", "hp": 294, "max_hp": 294}
    assert [m["move_id"] for m in b["moves"]] == ["strike", "spark-burst", "blaze-lunge", "rush"]
    assert "seed" not in str(run)  # a known seed would let the player predict hits and luck


def test_an_allowed_move_is_played(client, world):
    run = start(client, world).json()
    response = turn(client, run["run_id"], "spark-burst")
    assert response.status_code == 200
    b = response.json()["battle"]
    assert b["turn"] == 1 and b["player_moves"] == ["spark-burst"]
    assert {e["side"] for e in b["last_turn"]} == {"team", "wild"}
    assert b["wild"]["hp"] < b["wild"]["max_hp"] or not any(e["hit"] for e in b["last_turn"] if e["side"] == "team")


@pytest.mark.parametrize("body", [{"move_id": "deluge"}, {"move_id": "no-such-move"}])
def test_a_move_that_is_not_allowed_is_422_and_changes_nothing(client, world, body):
    run = start(client, world).json()
    response = client.post(f"/runs/{run['run_id']}/turns", json=body, headers=headers())
    assert response.status_code == 422 and response.json()["error"] == "move_not_allowed"
    assert client.get(f"/runs/{run['run_id']}", headers=headers()).json()["battle"]["turn"] == 0


@pytest.mark.parametrize("body", [{}, {"move_id": "strike", "damage": 9999}, {"move_id": "BAD MOVE"},
                                  {"move_id": ["strike"]}])
def test_a_malformed_turn_is_400(client, world, body):
    run = start(client, world).json()
    response = client.post(f"/runs/{run['run_id']}/turns", json=body, headers=headers())
    assert response.status_code == 400


def test_turns_on_someone_elses_or_an_unknown_run(client, world):
    run = start(client, world).json()
    assert turn(client, run["run_id"], "strike", player=OTHER).status_code == 403
    assert turn(client, uuid.uuid4(), "strike").status_code == 404
    assert client.post(f"/runs/{run['run_id']}/turns", json={"move_id": "strike"}).status_code == 401


def test_playing_turns_until_the_end_gives_the_result_with_the_chosen_moves(client, world, monkeypatch):
    monkeypatch.setattr("app.battle.new_seed", lambda: WIN_SEED)
    run = start(client, world).json()
    for _ in range(50):
        b = run["battle"]
        move = b["moves"][-1]["move_id"] if b["moves"] else None
        response = turn(client, run["run_id"], move)
        assert response.status_code == 200
        run = response.json()
        if run["status"] != "in_progress":
            break
    assert run["status"] in ("success", "failure")
    assert run["outcome"]["moves"] == run["battle"]["player_moves"] and run["battle"]["moves"] == []
    assert run["outcome"]["seed"] == WIN_SEED  # shown only now that the battle is over
    entry = world.historian.entries[run["run_id"]]
    assert entry["outcome"]["moves"] == run["outcome"]["moves"]  # the chosen actions are part of the result
    assert turn(client, run["run_id"], "strike").status_code == 409


def test_resolve_finishes_a_battle_that_was_started_by_hand(client, world, monkeypatch):
    monkeypatch.setattr("app.battle.new_seed", lambda: WIN_SEED)
    run = start(client, world).json()
    turn(client, run["run_id"], "strike")
    done = client.post(f"/runs/{run['run_id']}/resolve", headers=headers()).json()
    assert done["status"] in ("success", "failure") and done["outcome"]["moves"][0] == "strike"


def test_a_turn_resets_the_idle_timer(client, world, clock):
    run = start(client, world).json()
    clock.advance(minutes=9)
    assert turn(client, run["run_id"], "strike").status_code == 200
    clock.advance(minutes=9)  # 18 minutes after the start, but only 9 since the last turn
    assert turn(client, run["run_id"], "strike").status_code == 200
    clock.advance(minutes=10)
    response = turn(client, run["run_id"], "strike")
    assert response.status_code == 409 and response.json()["error"] == "run_expired"


def test_a_turn_played_twice_at_the_same_time_counts_once(client, world, repo):
    run = start(client, world).json()
    stale = repo.get_run(uuid.UUID(run["run_id"]))
    assert turn(client, run["run_id"], "strike").status_code == 200
    # a second request that read the run before the first one saved it
    assert repo.save_turn(stale.run_id, 0, {"turn": 1}, 10) is None


# --- US-27: challenge a friend ---------------------------------------------
def challenge(client, world, opponent=OTHER, team=None, player=PLAYER):
    team_id = team or world.ownership.add_team(player, EXAMPLE_TEAM, EXAMPLE_IVS)
    return client.post("/challenges", json={"opponent_id": str(opponent), "team_id": str(team_id)},
                       headers=headers(player))


def befriend_with_team(world, monsters=("mon-006",)):
    world.account.befriend(PLAYER, OTHER)
    world.ownership.active[OTHER] = world.ownership.add_team(OTHER, list(monsters))


def test_challenge_a_friend_is_played_at_once_and_seen_by_both(client, world, monkeypatch):
    befriend_with_team(world)
    monkeypatch.setattr("app.battle.new_seed", lambda: WIN_SEED)
    r = challenge(client, world)
    assert r.status_code == 201
    body = r.json()
    assert body["result"] == "won" and body["winner"] == "challenger" and body["seed"] == WIN_SEED
    assert len(body["challenger_team"]) == 3 and body["opponent_team"][0]["monster_id"] == "mon-006"
    theirs = client.get("/challenges", headers=headers(OTHER)).json()
    assert [c["challenge_id"] for c in theirs] == [body["challenge_id"]] and theirs[0]["result"] == "lost"
    one = client.get(f"/challenges/{body['challenge_id']}", headers=headers(OTHER))
    assert one.status_code == 200 and one.json()["result"] == "lost"
    stranger = client.get(f"/challenges/{body['challenge_id']}", headers=headers(uuid.uuid4()))
    assert stranger.status_code == 403
    assert client.get(f"/challenges/{uuid.uuid4()}", headers=headers()).status_code == 404


def test_challenge_rules(client, world):
    assert challenge(client, world, opponent=PLAYER).json()["error"] == "cannot_challenge_yourself"
    r = challenge(client, world)
    assert r.status_code == 403 and r.json()["error"] == "not_friends"
    world.account.befriend(PLAYER, OTHER)
    r = challenge(client, world)
    assert r.status_code == 409 and r.json()["error"] == "opponent_has_no_team"
    world.ownership.active[OTHER] = world.ownership.add_team(OTHER, ["mon-006"], valid=False)
    assert challenge(client, world).json()["error"] == "opponent_has_no_team"
    befriend_with_team(world)
    assert challenge(client, world, team=uuid.uuid4()).status_code == 404
    someone_elses = world.ownership.add_team(OTHER, ["mon-001"])
    assert challenge(client, world, team=someone_elses).status_code == 403
    bad = world.ownership.add_team(PLAYER, ["mon-001"], valid=False)
    assert challenge(client, world, team=bad).json()["error"] == "invalid_team"
    assert client.post("/challenges", json={"opponent_id": str(OTHER)}, headers=headers()).status_code == 400
    assert client.get("/challenges", headers=headers()).json() == []


def test_challenge_when_a_service_is_down_is_503(client, world):
    befriend_with_team(world)
    world.account.down = True
    assert challenge(client, world).status_code == 503
    world.account.down = False
    world.ownership.down = True
    assert challenge(client, world, team=uuid.uuid4()).status_code == 503
