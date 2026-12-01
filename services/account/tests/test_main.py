"""Unit tests of the account endpoints (no Docker, no database).

Each endpoint has valid cases (2xx) and invalid ones, following US-01, US-02, US-04, US-05.
"""

import time
import uuid

import jwt
import pytest

from conftest import PRIVATE_KEY

USER = {"username": "ash", "password": "Pikachu@12"}


def register(client, **overrides):
    return client.post("/auth/register", json={**USER, **overrides})


def login(client, **overrides):
    return client.post("/auth/login", json={**USER, **overrides})


def auth(client, **overrides):
    register(client, **overrides)
    token = login(client, **overrides).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


# --- US-01 register --------------------------------------------------------

def test_register_creates_player_without_password(client):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "ash" and body["display_name"] == "ash" and body["avatar"] == "default"
    uuid.UUID(body["id"])
    assert "password" not in str(body).lower()


def test_register_stores_a_salted_hash_not_the_password(client, repo):
    register(client)
    register(client, username="misty")
    hashes = [p["password_hash"] for p in repo.players.values()]
    assert all(h.startswith("scrypt$") and USER["password"] not in h for h in hashes)
    assert hashes[0] != hashes[1]  # same password, different salt


def test_register_duplicate_username_is_409_case_insensitive(client):
    assert register(client).status_code == 201
    for name in ("ash", "ASH"):
        response = register(client, username=name)
        assert response.status_code == 409
        assert response.json()["error"] == "username_taken"


@pytest.mark.parametrize("password", ["short1!", "nodigits!!", "NoSpecial123", "x" * 129 + "1!"])
def test_register_rejects_weak_passwords(client, password):
    response = register(client, password=password)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_password"


@pytest.mark.parametrize("username", ["ab", "a" * 21, "bad name", "a;drop", "<script>", "émile", "a/b"])
def test_register_rejects_bad_usernames(client, username):
    response = register(client, username=username)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_username"


def test_register_boundary_lengths(client):
    assert register(client, username="abc").status_code == 201
    assert register(client, username="a" * 20, password="Abcdef1!").status_code == 201


def test_register_missing_or_extra_fields_is_400(client):
    assert client.post("/auth/register", json={"username": "ash"}).status_code == 400
    assert client.post("/auth/register", json={**USER, "admin": True}).status_code == 400
    assert client.post("/auth/register", content=b"not json").status_code == 400


# --- US-02 login -----------------------------------------------------------

def test_login_returns_rs256_token_with_expected_claims(client):
    player_id = register(client).json()["id"]
    response = login(client)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 3600
    header = jwt.get_unverified_header(body["access_token"])
    assert header["alg"] == "RS256"
    claims = jwt.decode(body["access_token"], PRIVATE_KEY.public_key(), algorithms=["RS256"],
                        audience="monster-tamer", issuer="monster-tamer-account")
    assert claims["sub"] == player_id
    assert claims["exp"] - claims["iat"] == 3600
    uuid.UUID(claims["jti"])


def test_login_is_case_insensitive_on_username(client):
    register(client)
    assert login(client, username="ASH").status_code == 200


def test_wrong_password_and_unknown_user_give_the_same_answer(client):
    register(client)
    wrong = login(client, password="Wrong@1234")
    unknown = login(client, username="nobody")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {
        "error": "invalid_credentials", "message": "Invalid username or password."}


def test_login_missing_field_is_400(client):
    assert client.post("/auth/login", json={"username": "ash"}).status_code == 400


def test_lockout_after_five_failures_even_with_the_right_password(client):
    register(client)
    for _ in range(4):
        assert login(client, password="Wrong@1234").status_code == 401
    fifth = login(client, password="Wrong@1234")
    assert fifth.status_code == 429
    assert fifth.json()["error"] == "too_many_attempts"
    assert 0 < int(fifth.headers["retry-after"]) <= 900
    assert login(client).status_code == 429  # correct password, still locked


def test_successful_login_resets_the_failure_count(client):
    register(client)
    for _ in range(4):
        login(client, password="Wrong@1234")
    assert login(client).status_code == 200
    for _ in range(4):  # the count started again, so four more failures do not lock
        assert login(client, password="Wrong@1234").status_code == 401
    assert login(client).status_code == 200


def test_lockout_ends_after_the_duration(client, repo):
    register(client)
    for _ in range(5):
        login(client, password="Wrong@1234")
    next(iter(repo.players.values()))["locked_until"] = time.time() - 1
    assert login(client).status_code == 200


def test_lockout_is_per_account(client):
    register(client)
    register(client, username="misty")
    for _ in range(5):
        login(client, password="Wrong@1234")
    assert login(client, username="misty").status_code == 200


# --- OAuth2 password grant -------------------------------------------------

def form(client, data, **kw):
    return client.post("/auth/token", data=data, **kw)


def test_token_endpoint_password_grant(client):
    register(client)
    response = form(client, {"grant_type": "password", **USER})
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.headers["cache-control"] == "no-store"


def test_token_endpoint_errors_use_oauth_codes(client):
    register(client)
    cases = [
        ({"grant_type": "password", "username": "ash", "password": "Wrong@1234"}, 400, "invalid_grant"),
        ({"grant_type": "client_credentials", **USER}, 400, "unsupported_grant_type"),
        ({"grant_type": "password", "username": "ash"}, 400, "invalid_request"),
        ({}, 400, "invalid_request"),
    ]
    for data, status, error in cases:
        response = form(client, data)
        assert (response.status_code, response.json()["error"]) == (status, error)


def test_token_endpoint_rejects_json_and_duplicate_fields(client):
    assert client.post("/auth/token", json={"grant_type": "password", **USER}).status_code == 400
    response = client.post(
        "/auth/token", content=b"grant_type=password&username=ash&username=x&password=y",
        headers={"content-type": "application/x-www-form-urlencoded"})
    assert response.status_code == 400 and response.json()["error"] == "invalid_request"


def test_token_endpoint_lockout_is_429(client):
    register(client)
    for _ in range(5):
        response = form(client, {"grant_type": "password", "username": "ash", "password": "Wrong@1234"})
    assert response.status_code == 429
    assert "retry-after" in response.headers


def test_token_endpoint_body_size_limit(client):
    response = form(client, {"grant_type": "password", "username": "ash", "password": "x" * 5000})
    assert response.status_code == 400


# --- /me and logout (US-05) ------------------------------------------------

def test_me_returns_own_profile(client):
    headers = auth(client)
    response = client.get("/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["username"] == "ash"
    assert "password" not in str(response.json()).lower()


def test_me_without_or_with_bad_token_is_401(client):
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get("/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_token_signed_with_another_key_or_expired_is_401(client):
    register(client)
    pid = str(uuid.uuid4())
    now = int(time.time())
    base = {"sub": pid, "iss": "monster-tamer-account", "aud": "monster-tamer",
            "iat": now, "jti": str(uuid.uuid4())}
    from cryptography.hazmat.primitives.asymmetric import rsa
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode({**base, "exp": now + 3600}, other, algorithm="RS256")
    expired = jwt.encode({**base, "exp": now - 3600}, PRIVATE_KEY, algorithm="RS256")
    for token in (forged, expired):
        assert client.get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_logout_stops_the_token_working(client):
    headers = auth(client)
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/me", headers=headers).status_code == 401
    assert client.post("/auth/logout", headers=headers).status_code == 401


def test_logout_requires_a_token(client):
    assert client.post("/auth/logout").status_code == 401


def test_a_new_login_after_logout_works(client):
    headers = auth(client)
    client.post("/auth/logout", headers=headers)
    fresh = {"Authorization": f"Bearer {login(client).json()['access_token']}"}
    assert client.get("/me", headers=fresh).status_code == 200


# --- US-04 profile (optional) ----------------------------------------------

def test_patch_me_changes_name_and_avatar(client):
    headers = auth(client)
    response = client.patch("/me", json={"display_name": "Ash Ketchum", "avatar": "avatar_03"}, headers=headers)
    assert response.status_code == 200
    assert response.json()["display_name"] == "Ash Ketchum"
    assert client.get("/me", headers=headers).json()["avatar"] == "avatar_03"


@pytest.mark.parametrize("body", [
    {}, {"display_name": ""}, {"display_name": "<b>x</b>"}, {"display_name": "x" * 31},
    {"avatar": "../../etc/passwd"}, {"avatar": "nope"}, {"username": "hacker"},
])
def test_patch_me_invalid_input_changes_nothing(client, body):
    headers = auth(client)
    before = client.get("/me", headers=headers).json()
    assert client.patch("/me", json=body, headers=headers).status_code == 400
    assert client.get("/me", headers=headers).json() == before


def test_patch_me_requires_login(client):
    assert client.patch("/me", json={"avatar": "default"}).status_code == 401


def test_players_only_see_their_own_profile(client):
    a = auth(client)
    b = auth(client, username="misty")
    assert client.get("/me", headers=a).json()["username"] == "ash"
    assert client.get("/me", headers=b).json()["username"] == "misty"
