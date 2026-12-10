"""Account service: registration, login (OAuth2 password grant + JWT), logout, profile.

The API is docs/account.yaml. Passwords are stored as salted scrypt hashes.
Only this service can make tokens (RS256 private key); the other services
check them with the public key.
"""

import logging
import re
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated
from urllib.parse import parse_qs

from fastapi import Depends, FastAPI, Path, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import db
from .errors import ApiError, install_error_handlers
from .repository import AccountRepository, FriendRecord, PlayerRecord, PostgresAccountRepository, init_schema
from .security import DUMMY_HASH, hash_password, verify_password
from .tokens import InvalidToken, TokenClaims, issue_token, verify_token
from .validation import check_avatar, check_password, clean_display_name, clean_username

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("account")

# docs/game-rules.md: LOGIN_MAX_FAILED_ATTEMPTS and LOGIN_LOCKOUT_DURATION
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60
MAX_FORM_BYTES = 4096


@asynccontextmanager
async def lifespan(_app: FastAPI):
    conn = db.connect_with_retry()
    try:
        init_schema(conn)
    finally:
        conn.close()
    log.info("Database schema ready")
    yield


app = FastAPI(title="Monster Tamers - Account", version="0.2.0", lifespan=lifespan)
install_error_handlers(app)


# the tests replace this with a fake
def get_repo() -> Iterator[AccountRepository]:
    conn = db.connect()
    try:
        yield PostgresAccountRepository(conn)
    finally:
        conn.close()


Repo = Annotated[AccountRepository, Depends(get_repo)]
_bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Bodies
# ---------------------------------------------------------------------------
class Credentials(BaseModel):
    # length limits only stop huge inputs; the real rules are in validation.py
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, max_length=64)
    avatar: str | None = Field(default=None, max_length=32)


class PlayerOut(BaseModel):
    id: str
    username: str
    display_name: str
    avatar: str


# US-08: a faction is chosen once. It is the player's banner, shown in the game (no battle effect).
FACTIONS = {
    "ember-order": ("Ember Order", "fire"),
    "tide-circle": ("Tide Circle", "water"),
    "stone-guard": ("Stone Guard", "earth"),
    "dusk-pact": ("Dusk Pact", "dark"),
}


class FactionOption(BaseModel):
    id: str
    name: str
    element: str


class FactionOut(BaseModel):
    faction: str | None          # None until the player chooses
    options: list[FactionOption]


class FactionChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    faction: str = Field(max_length=32)


def _player_out(p: PlayerRecord) -> PlayerOut:
    return PlayerOut(id=str(p.id), username=p.username, display_name=p.display_name, avatar=p.avatar)


# ---------------------------------------------------------------------------
# Login (shared by /auth/login and /auth/token)
# ---------------------------------------------------------------------------
class LoginFailed(Exception):
    pass


class LockedOut(Exception):
    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after


def _authenticate(repo: AccountRepository, username: str, password: str) -> tuple[str, int]:
    """Checks the credentials and returns (token, expires_in).

    Wrong username and wrong password raise the same LoginFailed.
    """
    name = username.lower() if re.fullmatch(r"[A-Za-z0-9_]{1,20}", username) else None
    player = repo.by_username(name) if name else None
    if player is None:
        verify_password(password, DUMMY_HASH)  # same work as for a real user
        raise LoginFailed
    if player.locked_seconds > 0:
        raise LockedOut(player.locked_seconds)
    if not verify_password(password, player.password_hash):
        locked = repo.record_failure(player.id, MAX_FAILED_ATTEMPTS, LOCKOUT_SECONDS)
        if locked > 0:
            log.warning("Login locked for player %s", player.id)
            raise LockedOut(locked)
        raise LoginFailed
    if player.failed_attempts:
        repo.reset_failures(player.id)
    return issue_token(player.id)


def _token_body(token: str, expires_in: int) -> dict:
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in}  # nosec B105 - OAuth2 token type, not a password


_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}  # RFC 6749: token responses


# ---------------------------------------------------------------------------
# Current player (for /me and /auth/logout)
# ---------------------------------------------------------------------------
def _unauthorized() -> ApiError:
    return ApiError(401, "unauthorized", "Please log in again.", {"WWW-Authenticate": "Bearer"})


def current_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    repo: Repo,
) -> TokenClaims:
    if credentials is None:
        raise _unauthorized()
    try:
        claims = verify_token(credentials.credentials)
    except InvalidToken as exc:
        log.info("Rejected token: %s", exc)
        raise _unauthorized() from exc
    if repo.is_revoked(claims.jti):  # logged out
        raise _unauthorized()
    return claims


CurrentToken = Annotated[TokenClaims, Depends(current_token)]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/auth/register", status_code=201, response_model=PlayerOut)
def register(body: Credentials, repo: Repo) -> PlayerOut:
    """US-01. The starters are given by Ownership the first time the player opens the collection."""
    username = clean_username(body.username)
    check_password(body.password)
    player = repo.create_player(username, hash_password(body.password))
    if player is None:
        raise ApiError(409, "username_taken", "This username is already taken.")
    log.info("Registered player %s", player.id)
    return _player_out(player)


@app.post("/auth/login")
def login(body: Credentials, repo: Repo) -> JSONResponse:
    """US-02 for the frontend: same checks as /auth/token, JSON in."""
    try:
        token, expires_in = _authenticate(repo, body.username, body.password)
    except LoginFailed:
        raise ApiError(401, "invalid_credentials", "Invalid username or password.") from None
    except LockedOut as exc:
        raise ApiError(429, "too_many_attempts", "Too many failed attempts. Try again later.",
                       {"Retry-After": str(exc.retry_after)}) from None
    return JSONResponse(_token_body(token, expires_in), headers=_NO_STORE)


def _oauth_error(status: int, error: str, description: str, headers: dict | None = None):
    return JSONResponse({"error": error, "error_description": description},
                        status_code=status, headers={**_NO_STORE, **(headers or {})})


@app.post("/auth/token")
async def token(request: Request, repo: Repo) -> JSONResponse:
    """OAuth2 password grant (form data), as in RFC 6749 section 4.3."""
    if not request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
        return _oauth_error(400, "invalid_request", "Send the form as application/x-www-form-urlencoded.")
    raw = await request.body()
    if len(raw) > MAX_FORM_BYTES:
        return _oauth_error(400, "invalid_request", "Request too large.")
    try:
        form = parse_qs(raw.decode("utf-8"), keep_blank_values=True, strict_parsing=bool(raw))
    except (UnicodeDecodeError, ValueError):
        return _oauth_error(400, "invalid_request", "Malformed form data.")
    fields = {k: v[0] for k, v in form.items() if len(v) == 1}
    if len(fields) != len(form) or any(len(v) > 256 for v in fields.values()):
        return _oauth_error(400, "invalid_request", "Malformed form data.")
    grant_type, username, password = (fields.get(k) for k in ("grant_type", "username", "password"))
    if not grant_type or not username or not password:
        return _oauth_error(400, "invalid_request", "grant_type, username and password are required.")
    if grant_type != "password":
        return _oauth_error(400, "unsupported_grant_type", "Only the password grant is supported.")
    try:
        # scrypt and the DB calls block: run them off the event loop like the sync endpoints
        access_token, expires_in = await run_in_threadpool(_authenticate, repo, username, password)
    except LoginFailed:
        return _oauth_error(400, "invalid_grant", "Invalid username or password.")
    except LockedOut as exc:
        return _oauth_error(429, "too_many_attempts", "Too many failed attempts. Try again later.",
                            {"Retry-After": str(exc.retry_after)})
    return JSONResponse(_token_body(access_token, expires_in), headers=_NO_STORE)


@app.post("/auth/logout", status_code=204)
def logout(claims: CurrentToken, repo: Repo) -> Response:
    """The token's jti goes on a deny-list until it would have expired."""
    repo.revoke_token(claims.jti, claims.expires_at)
    return Response(status_code=204)


def _me(claims: TokenClaims, repo: AccountRepository) -> PlayerRecord:
    player = repo.by_id(claims.player_id)
    if player is None:
        raise _unauthorized()
    return player


@app.get("/me", response_model=PlayerOut)
def get_me(claims: CurrentToken, repo: Repo) -> PlayerOut:
    return _player_out(_me(claims, repo))


@app.patch("/me", response_model=PlayerOut)
def update_me(body: ProfileUpdate, claims: CurrentToken, repo: Repo) -> PlayerOut:
    """US-04 (optional). Invalid input changes nothing."""
    if body.display_name is None and body.avatar is None:
        raise ApiError(400, "invalid_request", "Send display_name and/or avatar.")
    _me(claims, repo)
    name = clean_display_name(body.display_name) if body.display_name is not None else None
    avatar = check_avatar(body.avatar) if body.avatar is not None else None
    return _player_out(repo.update_profile(claims.player_id, name, avatar))


def _faction_out(faction: str | None) -> FactionOut:
    options = [FactionOption(id=k, name=n, element=e) for k, (n, e) in FACTIONS.items()]
    return FactionOut(faction=faction, options=options)


@app.get("/me/faction", response_model=FactionOut)
def get_faction(claims: CurrentToken, repo: Repo) -> FactionOut:
    """US-08: the player's faction and the ones to choose from."""
    _me(claims, repo)
    return _faction_out(repo.faction(claims.player_id))


@app.post("/me/faction", response_model=FactionOut)
def choose_faction(body: FactionChoice, claims: CurrentToken, repo: Repo) -> FactionOut:
    """US-08: choose a faction, once. An unknown faction or a second choice changes nothing."""
    _me(claims, repo)
    if body.faction not in FACTIONS:
        raise ApiError(422, "unknown_faction", "This faction does not exist.")
    if not repo.choose_faction(claims.player_id, body.faction):
        raise ApiError(409, "faction_already_chosen", "You have already chosen a faction.")
    return _faction_out(body.faction)


# ---------------------------------------------------------------------------
# US-26 friends
# ---------------------------------------------------------------------------
class FriendOut(BaseModel):
    player_id: str
    username: str
    display_name: str


class FriendsOut(BaseModel):
    friends: list[FriendOut]
    incoming: list[FriendOut]   # requests waiting for my answer
    outgoing: list[FriendOut]   # my requests they have not answered yet


class FriendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=64)


class FriendCheckOut(BaseModel):
    friends: bool


OtherId = Annotated[uuid.UUID, Path()]


def _friends_out(rows: list[FriendRecord]) -> FriendsOut:
    pick = lambda status: [FriendOut(player_id=str(r.player_id), username=r.username,  # noqa: E731
                                     display_name=r.display_name) for r in rows if r.status == status]
    return FriendsOut(friends=pick("friend"), incoming=pick("incoming"), outgoing=pick("outgoing"))


@app.get("/me/friends", response_model=FriendsOut)
def list_friends(claims: CurrentToken, repo: Repo) -> FriendsOut:
    _me(claims, repo)
    return _friends_out(repo.friendships(claims.player_id))


@app.post("/me/friends", response_model=FriendsOut, status_code=201)
def request_friend(body: FriendRequest, claims: CurrentToken, repo: Repo, response: Response) -> FriendsOut:
    """Sends a friend request. If they had already asked me, we become friends at once (200)."""
    me = _me(claims, repo)
    other = repo.by_username(clean_username(body.username))
    if other is None:
        raise ApiError(404, "player_not_found", "There is no player with this username.")
    if other.id == me.id:
        raise ApiError(422, "cannot_befriend_yourself", "You cannot send a friend request to yourself.")
    result = repo.request_friend(me.id, other.id)
    if result == "already_friends":
        raise ApiError(409, "already_friends", "You are already friends.")
    if result == "already_requested":
        raise ApiError(409, "already_requested", "You have already sent a request to this player.")
    if result == "accepted":
        response.status_code = 200
    return _friends_out(repo.friendships(me.id))


@app.post("/me/friends/{player_id}/accept", response_model=FriendsOut)
def accept_friend(player_id: OtherId, claims: CurrentToken, repo: Repo) -> FriendsOut:
    me = _me(claims, repo)
    if not repo.accept_friend(me.id, player_id):
        raise ApiError(404, "no_friend_request", "This player has not sent you a friend request.")
    return _friends_out(repo.friendships(me.id))


@app.post("/me/friends/{player_id}/decline", response_model=FriendsOut)
def decline_friend(player_id: OtherId, claims: CurrentToken, repo: Repo) -> FriendsOut:
    me = _me(claims, repo)
    if not repo.delete_friendship(me.id, player_id, incoming_request_only=True):
        raise ApiError(404, "no_friend_request", "This player has not sent you a friend request.")
    return _friends_out(repo.friendships(me.id))


@app.delete("/me/friends/{player_id}", status_code=204)
def remove_friend(player_id: OtherId, claims: CurrentToken, repo: Repo) -> Response:
    """Removes a friend, or cancels my own request."""
    me = _me(claims, repo)
    if not repo.delete_friendship(me.id, player_id, incoming_request_only=False):
        raise ApiError(404, "not_friends", "This player is not your friend.")
    return Response(status_code=204)


@app.get("/internal/players/{player_id}/friends/{other_id}", response_model=FriendCheckOut)
def internal_are_friends(player_id: OtherId, other_id: Annotated[uuid.UUID, Path()], repo: Repo) -> FriendCheckOut:
    """For Encounter (US-27 challenges). The gateway blocks /internal/."""
    return FriendCheckOut(friends=repo.are_friends(player_id, other_id))
