"""Starter rule: a new player starts with no monsters and chooses one starter, once (US-06, US-07)."""

import secrets
import uuid
from typing import Protocol

from .repository import NewOwnedMonster, OwnershipRepository

PARTNER_IV = 7  # US-07: IVs of the one starter the player chooses (the same for everyone)
GENDERS = ("male", "female")


class StarterSource(Protocol):
    def starter_ids(self) -> list[str]: ...
    def monster_exists(self, monster_id: str) -> bool: ...


def new_starter(monster_id: str, iv: int = PARTNER_IV) -> NewOwnedMonster:
    return NewOwnedMonster(
        owned_id=uuid.uuid4(),
        monster_id=monster_id,
        source="starter",
        iv_hp=iv,
        iv_attack=iv,
        iv_defence=iv,
        gender=secrets.choice(GENDERS),  # gender doesn't matter in battles
    )


def ensure_starters(repo: OwnershipRepository, player_id: uuid.UUID) -> bool:
    # registers the player with an empty collection; the first monster is the chosen starter
    # returns True if the player was registered now
    if repo.has_player(player_id):
        return False
    return repo.grant_starters(player_id, [])
