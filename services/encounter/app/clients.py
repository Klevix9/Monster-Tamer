"""Calls to the other services (Monsters, Ownership, Historian, Account) over HTTPS.

The server certificate is always checked with our own CA. Calls have a short
timeout, and an unreachable service raises Unavailable, never a stack trace.
"""

import http.client
import json
import os
import ssl
import uuid
from typing import Protocol
from urllib.parse import quote, urlsplit

TIMEOUT_SECONDS = 3
MAX_BODY = 1_000_000


class Unavailable(Exception):
    """A service did not answer or answered something we cannot use."""


class Rejected(Exception):
    """A service answered with a 4xx we did not expect."""

    def __init__(self, status: int, body: object) -> None:
        super().__init__(f"answered {status}")
        self.status, self.body = status, body


def _call(base_url: str, method: str, path: str, payload: object | None = None) -> tuple[int, object]:
    url = urlsplit(base_url)
    if url.scheme != "https" or not url.hostname:
        raise ValueError("service URLs must be https:// addresses")
    tls = ssl.create_default_context(cafile=os.environ.get("CA_FILE", "/certs/ca.crt"))
    conn = http.client.HTTPSConnection(url.hostname, url.port or 443, context=tls, timeout=TIMEOUT_SECONDS)
    headers = {"Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        raw = response.read(MAX_BODY)
        return response.status, (json.loads(raw) if raw else None)
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        raise Unavailable(str(exc)) from exc
    finally:
        conn.close()


class MonstersApi(Protocol):
    def details(self, monster_ids: list[str]) -> dict[str, dict]: ...


class OwnershipApi(Protocol):
    def team(self, player_id: uuid.UUID, team_id: uuid.UUID) -> tuple[int, dict | None]: ...
    def active_team(self, player_id: uuid.UUID) -> tuple[int, dict | None]: ...
    def reward(self, player_id: uuid.UUID, run_id: uuid.UUID, monster_id: str,
               ivs: dict, gender: str) -> dict: ...


class HistorianApi(Protocol):
    def record(self, entry: dict) -> None: ...


class AccountApi(Protocol):
    def are_friends(self, a: uuid.UUID, b: uuid.UUID) -> bool: ...


class HttpMonsters:
    def __init__(self) -> None:
        self._base = os.environ.get("MONSTERS_URL", "https://monsters:5002")

    def details(self, monster_ids: list[str]) -> dict[str, dict]:
        ids = sorted(set(monster_ids))
        status, data = _call(self._base, "GET", "/internal/monsters?ids=" + quote(",".join(ids)))
        if status != 200 or not isinstance(data, list):
            raise Unavailable(f"monsters answered {status}")
        found = {m["id"]: m for m in data if isinstance(m, dict) and "id" in m}
        if not set(ids) <= found.keys():
            raise Unavailable("monsters did not return every monster asked for")
        return found


class HttpOwnership:
    def __init__(self) -> None:
        self._base = os.environ.get("OWNERSHIP_URL", "https://ownership:5001")

    def team(self, player_id, team_id):
        status, data = _call(self._base, "GET", f"/internal/players/{player_id}/teams/{team_id}")
        if status in (200, 403, 404):
            return status, data if isinstance(data, dict) else None
        raise Unavailable(f"ownership answered {status}")

    def active_team(self, player_id):
        status, data = _call(self._base, "GET", f"/internal/players/{player_id}/active-team")
        if status in (200, 404):
            return status, data if isinstance(data, dict) else None
        raise Unavailable(f"ownership answered {status}")

    def reward(self, player_id, run_id, monster_id, ivs, gender):
        payload = {"run_id": str(run_id), "monster_id": monster_id, "ivs": ivs, "gender": gender}
        status, data = _call(self._base, "POST", f"/internal/players/{player_id}/rewards", payload)
        if status in (200, 201) and isinstance(data, dict):
            return data
        if 400 <= status < 500:
            raise Rejected(status, data)
        raise Unavailable(f"ownership answered {status}")


class HttpHistorian:
    def __init__(self) -> None:
        self._base = os.environ.get("HISTORIAN_URL", "https://historian:5004")

    def record(self, entry):
        status, data = _call(self._base, "POST", "/internal/history", entry)
        if status in (200, 201):
            return
        if 400 <= status < 500:
            raise Rejected(status, data)
        raise Unavailable(f"historian answered {status}")


class HttpAccount:
    def __init__(self) -> None:
        self._base = os.environ.get("ACCOUNT_URL", "https://account:5000")

    def are_friends(self, a, b):
        status, data = _call(self._base, "GET", f"/internal/players/{a}/friends/{b}")
        if status == 200 and isinstance(data, dict) and isinstance(data.get("friends"), bool):
            return data["friends"]
        raise Unavailable(f"account answered {status}")
