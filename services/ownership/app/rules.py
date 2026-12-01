"""Team rules: size, owned monsters, no duplicates."""

import uuid
from dataclasses import dataclass

TEAM_MIN_SIZE = 1
TEAM_MAX_SIZE = 4
MAX_TEAMS = 3
MAX_COLLECTION = 50  # MAX_COLLECTION in docs/game-rules.md: a full collection gets no more rewards


@dataclass(frozen=True)
class Violation:
    rule: str
    message: str


def check_team(members: list[uuid.UUID], owned_ids: set[uuid.UUID]) -> list[Violation]:
    # returns every broken rule, empty list means the team is valid
    violations = []

    if not TEAM_MIN_SIZE <= len(members) <= TEAM_MAX_SIZE:
        violations.append(Violation(
            "team_size",
            f"A team has {TEAM_MIN_SIZE} to {TEAM_MAX_SIZE} monsters, this one has {len(members)}.",
        ))

    seen = set()
    repeated = []
    for owned_id in members:
        if owned_id in seen and owned_id not in repeated:
            repeated.append(owned_id)
        seen.add(owned_id)
    for owned_id in repeated:
        violations.append(Violation(
            "duplicate_member", f"Monster {owned_id} is in the team more than once.",
        ))

    for owned_id in sorted(seen - owned_ids, key=str):
        violations.append(Violation("not_owned", f"You do not own monster {owned_id}."))

    return violations
