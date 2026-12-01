import uuid


class InMemoryRepo:
    def __init__(self) -> None:
        self.entries: dict[str, dict] = {}

    def record(self, entry):
        stored = self.entries.get(entry["run_id"])
        if stored is None:
            self.entries[entry["run_id"]] = entry
            return "created"
        return "same" if stored == entry else "conflict"

    def get(self, run_id):
        return self.entries.get(str(run_id))

    def list_for(self, player_id, limit, offset):
        mine = [e for e in self.entries.values() if e["player_id"] == str(player_id)]
        mine.sort(key=lambda e: e["ended_at"], reverse=True)
        return mine[offset:offset + limit]
