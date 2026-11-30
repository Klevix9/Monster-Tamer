"""Gets the player from the token. No valid token means 401."""

import logging
import uuid
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .errors import ApiError
from .tokens import InvalidToken, verify_token

log = logging.getLogger("ownership.auth")

# we return our own 401 instead of the default one
_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> ApiError:
    return ApiError(401, "unauthorized", "Please log in again.", {"WWW-Authenticate": "Bearer"})


def current_player(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> uuid.UUID:
    if credentials is None:
        raise _unauthorized()
    try:
        return verify_token(credentials.credentials)
    except InvalidToken as exc:
        log.info("Rejected token: %s", exc)
        raise _unauthorized() from exc


Player = Annotated[uuid.UUID, Depends(current_player)]
