"""Performance tests (Locust) against the HTTPS gateway.

Two kinds of simulated players:

* Browser  (weight 3): read-heavy. Logs in and browses the monster catalogue and the
  encounter list. The Monsters service reads from its database on every request.
* Tamer    (weight 1): the whole game loop. Registers, logs in, chooses a starter,
  builds a team, then repeats start encounter -> resolve -> look at history.
  This is the write path: Encounter, Ownership (reward), Historian, three databases.

Run (see the README):
    locust -f tests/locust/locustfile.py --headless -u 20 -r 5 -t 30s \
           --host https://localhost:8443 --csv tests/locust/results/run
"""

import itertools
import os
import random
import time
from pathlib import Path

from locust import HttpUser, between, task

CA_FILE = os.environ.get("CA_FILE", str(Path(__file__).resolve().parents[2] / "certs" / "out" / "ca.crt"))
PASSWORD = "Pikachu@12"
ENCOUNTERS = ["pebble-path", "river-ambush", "ember-cave"]  # easy and medium ones
STARTERS = ["mon-001", "mon-002", "mon-003"]
_counter = itertools.count(1)


def _new_username() -> str:
    # unique across runs and across users: "lt" + time + counter, at most 20 characters
    return f"lt{int(time.time()) % 10**8:08d}{next(_counter):05d}"[:20]


class Player(HttpUser):
    abstract = True
    wait_time = between(0.5, 2)

    def on_start(self) -> None:
        self.client.verify = CA_FILE  # our own CA signs the gateway certificate
        self.username = _new_username()
        with self.client.post("/auth/register", json={"username": self.username, "password": PASSWORD},
                              name="POST /auth/register", catch_response=True) as r:
            if r.status_code != 201:
                r.failure(f"register answered {r.status_code}")
        self.login()

    def login(self) -> None:
        with self.client.post("/auth/token", data={"grant_type": "password", "username": self.username,
                                                   "password": PASSWORD},
                              name="POST /auth/token", catch_response=True) as r:
            if r.status_code == 200:
                self.client.headers["Authorization"] = "Bearer " + r.json()["access_token"]
            else:
                r.failure(f"login answered {r.status_code}")


class Browser(Player):
    weight = 3

    @task(5)
    def list_monsters(self) -> None:
        self.client.get("/monsters", name="GET /monsters")

    @task(3)
    def one_monster(self) -> None:
        self.client.get(f"/monsters/mon-{random.randint(1, 15):03d}", name="GET /monsters/{id}")

    @task(2)
    def monster_image(self) -> None:
        self.client.get(f"/monsters/mon-{random.randint(1, 15):03d}/image", name="GET /monsters/{id}/image")

    @task(2)
    def list_encounters(self) -> None:
        self.client.get("/encounters", name="GET /encounters")

    @task(1)
    def profile(self) -> None:
        self.client.get("/me", name="GET /me")


class Tamer(Player):
    weight = 1
    team_id: str | None = None

    def on_start(self) -> None:
        super().on_start()
        # a new player has no monsters until they choose a starter
        with self.client.post("/collection/starter", json={"monster_id": random.choice(STARTERS)},
                              name="POST /collection/starter", catch_response=True) as r:
            if r.status_code != 201:
                r.failure(f"choose starter answered {r.status_code}")
                return
            members = [r.json()["owned_id"]]
        with self.client.post("/teams", json={"name": "Load team", "members": members},
                              name="POST /teams", catch_response=True) as r:
            if r.status_code == 201:
                self.team_id = r.json()["team_id"]
            else:
                r.failure(f"create team answered {r.status_code}")

    @task(5)
    def play_an_encounter(self) -> None:
        if not self.team_id:
            return
        with self.client.post(f"/encounters/{random.choice(ENCOUNTERS)}/runs", json={"team_id": self.team_id},
                              name="POST /encounters/{id}/runs", catch_response=True) as r:
            if r.status_code != 201:
                r.failure(f"start answered {r.status_code}")
                return
            run_id = r.json()["run_id"]
        with self.client.post(f"/runs/{run_id}/resolve", name="POST /runs/{id}/resolve", catch_response=True) as r:
            if r.status_code != 200 or r.json()["status"] not in ("success", "failure"):
                r.failure(f"resolve answered {r.status_code}")

    @task(2)
    def history(self) -> None:
        self.client.get("/history", name="GET /history")

    @task(1)
    def collection(self) -> None:
        self.client.get("/collection", name="GET /collection")
