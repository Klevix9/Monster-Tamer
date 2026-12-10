"""Token tests: only a valid token is accepted."""

import time
import uuid

import pytest
from helpers import (
    ATTACKER_KEY,
    DROP,
    hs256_with_public_key_token,
    make_token,
    none_alg_token,
)

from app.tokens import InvalidToken, verify_token


def test_valid_token_gives_the_player_id():
    player = uuid.uuid4()
    assert verify_token(make_token(sub=player)) == player


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(lambda: make_token(exp=int(time.time()) - 3600), id="expired"),
        pytest.param(lambda: make_token(iss="someone-else"), id="wrong-issuer"),
        pytest.param(lambda: make_token(aud="another-app"), id="wrong-audience"),
        pytest.param(lambda: make_token(key=ATTACKER_KEY), id="signed-by-unknown-key"),
        pytest.param(none_alg_token, id="alg-none"),
        pytest.param(hs256_with_public_key_token, id="hs256-with-public-key"),
        pytest.param(lambda: make_token(exp=DROP), id="no-expiry"),
        pytest.param(lambda: make_token(sub=DROP), id="no-subject"),
        pytest.param(lambda: make_token(sub="not-a-uuid"), id="subject-not-a-player-id"),
        pytest.param(lambda: "not.a.token", id="garbage"),
    ],
)
def test_bad_tokens_are_refused(token):
    with pytest.raises(InvalidToken):
        verify_token(token())


def test_tampered_token_is_refused():
    header, payload, signature = make_token().split(".")
    other_payload = make_token(sub=uuid.uuid4()).split(".")[1]
    with pytest.raises(InvalidToken):
        verify_token(f"{header}.{other_payload}.{signature}")
