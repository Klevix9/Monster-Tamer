"""Checks the player's login token and returns the player id."""

import os
import uuid
from functools import lru_cache
from pathlib import Path

import jwt

ALGORITHMS = ["RS256"]
DEFAULT_ISSUER = "monster-tamer-account"
DEFAULT_AUDIENCE = "monster-tamer"
REQUIRED_CLAIMS = ["exp", "iat", "sub", "iss", "aud"]
CLOCK_LEEWAY_SECONDS = 30


class InvalidToken(Exception):
    pass


@lru_cache(maxsize=4)
def _read_public_key(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def public_key() -> str:
    # public key file, created by certs/generate-certs.sh
    return _read_public_key(os.environ.get("JWT_PUBLIC_KEY_FILE", "/run/secrets/jwt_public_key"))


def verify_token(token: str) -> uuid.UUID:
    # only RS256 is accepted, and the token must not be expired
    # and must come from our account service
    try:
        claims = jwt.decode(
            token,
            public_key(),
            algorithms=ALGORITHMS,
            issuer=os.environ.get("JWT_ISSUER", DEFAULT_ISSUER),
            audience=os.environ.get("JWT_AUDIENCE", DEFAULT_AUDIENCE),
            options={"require": REQUIRED_CLAIMS},
            leeway=CLOCK_LEEWAY_SECONDS,
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidToken(str(exc)) from exc
    try:
        return uuid.UUID(str(claims["sub"]))
    except ValueError as exc:
        raise InvalidToken("sub is not a player id") from exc
