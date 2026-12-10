"""The encounter battle: pure functions, no database, no network.

The rules are in docs/EncounterRules.md. All randomness comes from the seed, so
the same seed and the same saved team always give the same result.
"""

import hashlib
import math
import secrets
import string
from dataclasses import dataclass

MAX_ROUNDS = 50
HP_FACTOR = 3  # battle HP = final HP x 3
BEATS = {"water": "fire", "fire": "earth", "earth": "water"}  # key beats value; dark is neutral
BONUS_WIN, BONUS_LOSE = 1.25, 0.80
SEED_ALPHABET = string.ascii_lowercase + string.digits
SEED_LENGTH = 16


@dataclass(frozen=True)
class Fighter:
    monster_id: str
    elements: tuple[str, ...]
    hp: int       # final HP (before x3)
    attack: int
    defence: int


@dataclass(frozen=True)
class BattleResult:
    won: bool
    rounds: int
    wild_hp_left: int            # battle HP, 0 if the wild monster was defeated
    team_defeated: int           # how many team monsters fainted
    defeated_in_round: list[int]  # round in which each fainted team monster went down


def new_seed() -> str:
    return "".join(secrets.choice(SEED_ALPHABET) for _ in range(SEED_LENGTH))


def round_half_up(value: float) -> int:
    return math.floor(value + 0.5 + 1e-9)


def unit(seed: str, label: str) -> float:
    """A repeatable number U in [0, 1] for this seed and label."""
    digest = hashlib.sha256(f"{seed}:{label}".encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def luck(seed: str, rnd: int, side: str) -> float:
    return 0.85 + 0.30 * unit(seed, f"{rnd}:{side}")


def element_bonus(attacker: tuple[str, ...], defender: tuple[str, ...]) -> float:
    """x1.25 if the attacker's element beats the defender's, x0.80 if it loses, else x1.00.

    With two elements, every pair is evaluated and the bonuses are averaged.
    """
    total = 0.0
    for a in attacker:
        for d in defender:
            if BEATS.get(a) == d:
                total += BONUS_WIN
            elif BEATS.get(d) == a:
                total += BONUS_LOSE
            else:
                total += 1.0
    return total / (len(attacker) * len(defender))


def damage(attacker: Fighter, defender: Fighter, seed: str, rnd: int, side: str) -> int:
    raw = (attacker.attack * element_bonus(attacker.elements, defender.elements)
           * luck(seed, rnd, side) * 100 / (100 + defender.defence))
    return max(1, round_half_up(raw))


def final_stat(species_value: int, iv: int) -> int:
    return species_value + iv


def scale_wild(species: Fighter, enemy_scale: float) -> Fighter:
    return Fighter(
        species.monster_id, species.elements,
        round_half_up(species.hp * enemy_scale),
        round_half_up(species.attack * enemy_scale),
        round_half_up(species.defence * enemy_scale),
    )


def simulate(team: list[Fighter], wild: Fighter, seed: str) -> BattleResult:
    if not team:
        raise ValueError("a team needs at least one monster")
    team_hp = [f.hp * HP_FACTOR for f in team]
    wild_hp = wild.hp * HP_FACTOR
    current = 0
    fainted: list[int] = []
    rnd = 0
    while rnd < MAX_ROUNDS:
        rnd += 1
        wild_hp -= damage(team[current], wild, seed, rnd, "team")  # the team attacks first
        if wild_hp <= 0:
            return BattleResult(True, rnd, 0, len(fainted), fainted)
        team_hp[current] -= damage(wild, team[current], seed, rnd, "enemy")
        if team_hp[current] <= 0:
            fainted.append(rnd)
            current += 1
            if current == len(team):
                return BattleResult(False, rnd, wild_hp, len(fainted), fainted)
    return BattleResult(False, MAX_ROUNDS, wild_hp, len(fainted), fainted)  # no winner after 50 rounds


@dataclass(frozen=True)
class RewardRoll:
    iv_hp: int
    iv_attack: int
    iv_defence: int
    gender: str


def roll_reward(seed: str) -> RewardRoll:
    """IVs (0-10) and gender of the monster won, from the seed (EncounterRules section 7)."""
    def iv(name: str) -> int:
        return math.floor(unit(seed, f"reward:{name}") * 11)
    gender = "male" if unit(seed, "reward:gender") < 0.5 else "female"
    return RewardRoll(iv("hp"), iv("attack"), iv("defence"), gender)
