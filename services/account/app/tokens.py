"""Makes (RS256) and checks the player's login token.

Only this service holds the private key. The other services only have the
public key, so they can check tokens but never make them.
"""

import os
import time
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization

ALGORITHM = "RS256"
ISSUER = os.environ.get("JWT_ISSUER", "monster-tamer-account")
AUDIENCE = os.environ.get("JWT_AUDIENCE", "monster-tamer")
LIFETIME_SECONDS = 3600  # JWT_LIFETIME in docs/game-rules.md
REQUIRED_CLAIMS = ["exp", "iat", "sub", "iss", "aud", "jti"]
CLOCK_LEEWAY_SECONDS = 30


class InvalidToken(Exception):
    pass


@dataclass(frozen=True)
class TokenClaims:
    player_id: uuid.UUID
    jti: str
    expires_at: int


@lru_cache(maxsize=1)
def _private_key():
    path = os.environ.get("JWT_PRIVATE_KEY_FILE", "/run/secrets/jwt_private_key")
    return serialization.load_pem_private_key(Path(path).read_bytes(), password=None)


def issue_token(player_id: uuid.UUID) -> tuple[str, int]:
    now = int(time.time())
    claims = {
        "sub": str(player_id),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + LIFETIME_SECONDS,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, _private_key(), algorithm=ALGORITHM), LIFETIME_SECONDS


def verify_token(token: str) -> TokenClaims:
    try:
        claims = jwt.decode(
            token,
            _private_key().public_key(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": REQUIRED_CLAIMS},
            leeway=CLOCK_LEEWAY_SECONDS,
        )
        return TokenClaims(uuid.UUID(str(claims["sub"])), str(claims["jti"]), int(claims["exp"]))
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise InvalidToken(str(exc)) from exc
