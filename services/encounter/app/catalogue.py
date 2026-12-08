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


# ---------------------------------------------------------------------------
# Moves (US-22). Battle rules, so they live here and not in the Monsters catalogue.
# The moves of each monster are copied into the run when it starts, like its stats.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Move:
    move_id: str
    name: str
    element: str | None  # None = neutral, no element bonus
    power: int           # 50 = the base damage of docs/EncounterRules.md
    accuracy: int        # percent chance to hit


MOVES = {m.move_id: m for m in [
    Move("strike", "Strike", None, 40, 100),
    Move("rush", "Rush", None, 60, 90),
    Move("crushing-blow", "Crushing Blow", None, 85, 75),
    Move("spark-burst", "Spark Burst", "fire", 55, 100),
    Move("blaze-lunge", "Blaze Lunge", "fire", 75, 85),
    Move("inferno-ring", "Inferno Ring", "fire", 95, 70),
    Move("splash-jet", "Splash Jet", "water", 55, 100),
    Move("riptide", "Riptide", "water", 75, 85),
    Move("deluge", "Deluge", "water", 95, 70),
    Move("pebble-toss", "Pebble Toss", "earth", 55, 100),
    Move("rockfall", "Rockfall", "earth", 75, 85),
    Move("quake", "Quake", "earth", 95, 70),
    Move("shade-claw", "Shade Claw", "dark", 55, 100),
    Move("night-bite", "Night Bite", "dark", 75, 85),
    Move("void-pulse", "Void Pulse", "dark", 95, 70),
]}

SPECIES_MOVES = {
    "mon-001": ("strike", "spark-burst", "blaze-lunge", "rush"),
    "mon-002": ("strike", "splash-jet", "riptide", "rush"),
    "mon-003": ("strike", "pebble-toss", "rockfall", "crushing-blow"),
    "mon-004": ("strike", "spark-burst", "blaze-lunge", "rush"),
    "mon-005": ("strike", "splash-jet", "riptide", "crushing-blow"),
    "mon-006": ("strike", "pebble-toss", "rockfall", "rush"),
    "mon-007": ("strike", "shade-claw", "night-bite", "rush"),
    "mon-008": ("rush", "spark-burst", "blaze-lunge", "inferno-ring"),
    "mon-009": ("rush", "splash-jet", "riptide", "deluge"),
    "mon-010": ("crushing-blow", "pebble-toss", "rockfall", "quake"),
    "mon-011": ("rush", "shade-claw", "night-bite", "void-pulse"),
    "mon-012": ("blaze-lunge", "inferno-ring", "night-bite", "void-pulse"),
    "mon-013": ("crushing-blow", "splash-jet", "riptide", "deluge"),
    "mon-014": ("rush", "shade-claw", "night-bite", "void-pulse"),
    "mon-015": ("rockfall", "quake", "night-bite", "crushing-blow"),
}
DEFAULT_MOVES = ("strike", "rush")  # a species added to the catalogue later still has something to do


def moves_of(monster_id: str) -> list[str]:
    return list(SPECIES_MOVES.get(monster_id, DEFAULT_MOVES))
