"""Starter rule: a new player gets all the starter monsters, once."""

import secrets
import uuid
from typing import Protocol

from .repository import NewOwnedMonster, OwnershipRepository

# same IVs for everyone so all players start equal
STARTER_IV = 5
PARTNER_IV = 7  # US-07: the starter the player chooses is a bit stronger
GENDERS = ("male", "female")


class StarterSource(Protocol):
    def starter_ids(self) -> list[str]: ...
    def monster_exists(self, monster_id: str) -> bool: ...


def new_starter(monster_id: str, iv: int = STARTER_IV) -> NewOwnedMonster:
    return NewOwnedMonster(
        owned_id=uuid.uuid4(),
        monster_id=monster_id,
        source="starter",
        iv_hp=iv,
        iv_attack=iv,
        iv_defence=iv,
        gender=secrets.choice(GENDERS),  # gender doesn't matter in battles
    )


def ensure_starters(repo: OwnershipRepository, monsters: StarterSource, player_id: uuid.UUID) -> bool:
    # returns True if the starters were given now
    if repo.has_player(player_id):
        return False
    starters = [new_starter(monster_id) for monster_id in monsters.starter_ids()]
    return repo.grant_starters(player_id, starters)
