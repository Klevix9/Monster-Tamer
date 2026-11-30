"""Tests for the monsters endpoints (no database needed)."""

import pytest

from helpers import ATTACKER_KEY, make_token

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PLAYER_PATHS = ["/monsters", "/monsters/mon-001", "/monsters/mon-001/image"]


def test_health(anon):
    response = anon.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# login token

@pytest.mark.parametrize("path", PLAYER_PATHS)
def test_no_token_is_401(anon, path):
    response = anon.get(path)
    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized", "message": "Please log in again."}
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("path", PLAYER_PATHS)
def test_fake_token_is_401(anon, path):
    token = make_token(key=ATTACKER_KEY)
    assert anon.get(path, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_unknown_monster_without_token_is_401_not_404(anon):
    assert anon.get("/monsters/does-not-exist").status_code == 401


def test_bad_id_without_token_is_401_not_400(anon):
    assert anon.get("/monsters/BAD_ID!").status_code == 401


# list

def test_list_shows_every_seed_monster_with_name_and_image(client, seed):
    response = client.get("/monsters")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == len(seed) > 0
    assert {m["id"] for m in body} == {m.id for m, _ in seed}
    for monster in body:
        assert monster["name"]
        assert monster["image_url"] == f"/monsters/{monster['id']}/image"


def test_list_filters_by_element(client):
    body = client.get("/monsters", params={"element": "dark"}).json()
    assert body
    assert all("dark" in m["elements"] for m in body)


def test_list_rejects_unknown_element(client):
    response = client.get("/monsters", params={"element": "lava"})
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


# one monster

def test_get_known_monster(client):
    response = client.get("/monsters/mon-001")
    assert response.status_code == 200
    assert response.json() == {
        "id": "mon-001",
        "name": "Flameling",
        "image_url": "/monsters/mon-001/image",
        "elements": ["fire"],
        "rarity": "common",
        "starter": True,
        "stats": {"hp": 60, "attack": 70, "defence": 40, "speed": 75},
    }


def test_get_unknown_monster_is_404(client):
    response = client.get("/monsters/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"error": "monster_not_found", "message": "This monster does not exist."}


def test_get_monster_rejects_bad_id(client):
    response = client.get("/monsters/BAD_ID!")
    assert response.status_code == 400
    assert response.json() == {"error": "invalid_request", "message": "Invalid value for 'monster_id'."}


def test_image_is_a_png(client):
    response = client.get("/monsters/mon-001/image")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(PNG_SIGNATURE)


def test_image_of_unknown_monster_is_404(client):
    assert client.get("/monsters/does-not-exist/image").status_code == 404


# internal (used by ownership and encounter)

def test_internal_monsters_in_requested_order_with_duplicates(anon):
    response = anon.get("/internal/monsters", params={"ids": "mon-002,mon-001,mon-002"})
    assert response.status_code == 200
    assert [m["id"] for m in response.json()] == ["mon-002", "mon-001", "mon-002"]
    assert "stats" in response.json()[0]


def test_internal_monsters_unknown_id_is_404(anon):
    response = anon.get("/internal/monsters", params={"ids": "mon-001,ghostcat"})
    assert response.status_code == 404
    assert "ghostcat" in response.json()["message"]


def test_internal_monsters_rejects_too_many_ids(anon):
    ids = ",".join(["mon-001"] * 21)
    assert anon.get("/internal/monsters", params={"ids": ids}).status_code == 400


def test_internal_monsters_requires_ids(anon):
    assert anon.get("/internal/monsters").status_code == 400


def test_internal_starters_are_only_starters(anon, seed):
    response = anon.get("/internal/starters")
    assert response.status_code == 200
    expected = {m.id for m, _ in seed if m.is_starter}
    assert {m["id"] for m in response.json()} == expected


def test_unknown_path_uses_json_error_format(anon):
    response = anon.get("/nope")
    assert response.status_code == 404
    assert response.json() == {"error": "not_found", "message": "Not found."}
