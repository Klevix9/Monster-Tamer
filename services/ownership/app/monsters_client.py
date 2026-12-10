"""Asks the monsters service about monsters (starters, does a monster exist)."""

import http.client
import json
import os
import re
import ssl
from urllib.parse import urlsplit

MONSTER_ID = re.compile(r"^[a-z0-9-]{1,40}$")
TIMEOUT_SECONDS = 3


class MonstersUnavailable(Exception):
    pass


class MonstersClient:
    def __init__(self, base_url: str | None = None, ca_file: str | None = None) -> None:
        url = urlsplit(base_url or os.environ.get("MONSTERS_URL", "https://monsters:5002"))
        if url.scheme != "https" or not url.hostname:
            raise ValueError("MONSTERS_URL must be an https:// address")
        self._host, self._port = url.hostname, url.port or 443
        self._ca_file = ca_file or os.environ.get("CA_FILE", "/certs/ca.crt")

    def _get(self, path: str) -> tuple[int, object]:
        # https call, the monsters certificate is checked with our CA
        tls = ssl.create_default_context(cafile=self._ca_file)
        conn = http.client.HTTPSConnection(self._host, self._port, context=tls, timeout=TIMEOUT_SECONDS)
        try:
            conn.request("GET", path, headers={"Accept": "application/json"})
            response = conn.getresponse()
            body = response.read(1_000_000)
            return response.status, json.loads(body)
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
            raise MonstersUnavailable(str(exc)) from exc
        finally:
            conn.close()

    def _get_json(self, path: str):
        status, data = self._get(path)
        if status != 200:
            raise MonstersUnavailable(f"monsters answered {status}")
        return data

    def starter_ids(self) -> list[str]:
        data = self._get_json("/internal/starters")
        # check the answer before using it
        if not isinstance(data, list) or not data:
            raise MonstersUnavailable("starter list is empty or not a list")
        ids = [m.get("id") if isinstance(m, dict) else None for m in data]
        if not all(isinstance(i, str) and MONSTER_ID.fullmatch(i) for i in ids):
            raise MonstersUnavailable("starter list has an invalid monster id")
        return ids

    def monster_exists(self, monster_id: str) -> bool:
        if not MONSTER_ID.fullmatch(monster_id):
            return False
        status, _ = self._get(f"/internal/monsters?ids={monster_id}")
        if status == 200:
            return True
        if status == 404:
            return False
        raise MonstersUnavailable(f"monsters answered {status}")
