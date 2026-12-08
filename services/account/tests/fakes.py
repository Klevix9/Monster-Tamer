"""An in-memory AccountRepository, so unit tests run without Postgres."""

import time
import uuid

from app.repository import FriendRecord, PlayerRecord


class InMemoryRepo:
    def __init__(self) -> None:
        self.players: dict[uuid.UUID, dict] = {}
        self.revoked: dict[str, int] = {}
        self.pairs: dict[frozenset, dict] = {}  # US-26: {requester, accepted}

    def _record(self, d: dict) -> PlayerRecord:
        locked = max(0, int(d["locked_until"] - time.time() + 0.999)) if d["locked_until"] else 0
        return PlayerRecord(d["id"], d["username"], d["display_name"], d["avatar"],
                            d["password_hash"], d["failed"], locked)

    def create_player(self, username, password_hash):
        if any(p["username"] == username for p in self.players.values()):
            return None
        pid = uuid.uuid4()
        self.players[pid] = dict(id=pid, username=username, display_name=username, avatar="default",
                                 password_hash=password_hash, failed=0, locked_until=None, faction=None)
        return self._record(self.players[pid])

    def by_username(self, username):
        for d in self.players.values():
            if d["username"] == username:
                return self._record(d)
        return None

    def by_id(self, player_id):
        d = self.players.get(player_id)
        return self._record(d) if d else None

    def record_failure(self, player_id, max_attempts, lock_seconds):
        d = self.players[player_id]
        if d["locked_until"] and d["locked_until"] <= time.time():
            d["failed"] = 0
        d["failed"] += 1
        d["locked_until"] = time.time() + lock_seconds if d["failed"] >= max_attempts else None
        return self._record(d).locked_seconds

    def reset_failures(self, player_id):
        self.players[player_id].update(failed=0, locked_until=None)

    def update_profile(self, player_id, display_name, avatar):
        d = self.players[player_id]
        if display_name is not None:
            d["display_name"] = display_name
        if avatar is not None:
            d["avatar"] = avatar
        return self._record(d)

    def revoke_token(self, jti, expires_at):
        self.revoked[jti] = expires_at

    def is_revoked(self, jti):
        return jti in self.revoked

    def faction(self, player_id):
        return self.players[player_id]["faction"]

    def choose_faction(self, player_id, faction):
        d = self.players[player_id]
        if d["faction"] is not None:
            return False
        d["faction"] = faction
        return True

    def friendships(self, player_id):
        rows = []
        for pair, f in self.pairs.items():
            if player_id in pair:
                (other,) = pair - {player_id}
                status = "friend" if f["accepted"] else "outgoing" if f["requester"] == player_id else "incoming"
                d = self.players[other]
                rows.append(FriendRecord(other, d["username"], d["display_name"], status))
        return sorted(rows, key=lambda r: r.username)

    def request_friend(self, player_id, other):
        pair = frozenset((player_id, other))
        f = self.pairs.get(pair)
        if f is None:
            self.pairs[pair] = {"requester": player_id, "accepted": False}
            return "requested"
        if f["accepted"]:
            return "already_friends"
        if f["requester"] == player_id:
            return "already_requested"
        f["accepted"] = True
        return "accepted"

    def accept_friend(self, player_id, other):
        f = self.pairs.get(frozenset((player_id, other)))
        if f and not f["accepted"] and f["requester"] == other:
            f["accepted"] = True
            return True
        return False

    def delete_friendship(self, player_id, other, incoming_request_only):
        pair = frozenset((player_id, other))
        f = self.pairs.get(pair)
        if f is None:
            return False
        mine = f["requester"] == player_id
        ok = (not f["accepted"] and not mine) if incoming_request_only else (f["accepted"] or mine)
        if ok:
            del self.pairs[pair]
        return ok

    def are_friends(self, a, b):
        f = self.pairs.get(frozenset((a, b)))
        return bool(f and f["accepted"])
