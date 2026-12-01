"""The encounters players can start. Fixed list (the wild monsters come from the Monsters service).

Difficulty values come from docs/EncounterRules.md section 1.
"""

from dataclasses import dataclass

ENEMY_SCALE = {"easy": 0.8, "medium": 1.2, "hard": 1.5, "boss": 1.8}
MAX_TEAM_SIZE = 4  # TEAM_MAX_SIZE in docs/game-rules.md
RUN_MINUTES = 10  # ENCOUNTER_TIMEOUT


@dataclass(frozen=True)
class Encounter:
    encounter_id: str
    name: str
    description: str
    difficulty: str
    wild_monster_id: str

    @property
    def enemy_scale(self) -> float:
        return ENEMY_SCALE[self.difficulty]

    @property
    def reward_monster_id(self) -> str:
        return self.wild_monster_id  # the reward is the wild monster


ENCOUNTERS = [
    Encounter("pebble-path", "Pebble path", "A Pebblit blocks the mountain path.", "easy", "mon-006"),
    Encounter("river-ambush", "River ambush", "A Bubbleback splashes out of the river.", "easy", "mon-005"),
    Encounter("ember-cave", "Ember cave", "An Emberpup guards the warm cave.", "medium", "mon-004"),
    Encounter("shadow-woods", "Shadow woods", "A Shadowling slips between the trees.", "medium", "mon-007"),
    Encounter("dusk-hunt", "Dusk hunt", "A Duskfang stalks you at nightfall.", "hard", "mon-011"),
    Encounter("storm-coast", "Storm coast", "A Tidecaller calls the waves.", "hard", "mon-009"),
    Encounter("volcano-lair", "Volcano lair", "The mighty Infernox wakes up.", "boss", "mon-012"),
]
BY_ID = {e.encounter_id: e for e in ENCOUNTERS}
