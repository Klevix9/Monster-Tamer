"""The encounter battle: pure functions, no database, no network.

The rules are in docs/EncounterRules.md. A battle is played one turn at a time
(US-22): the player picks a move for the active monster, the wild monster picks
one too, and the player's monster always acts first. All randomness (hits, luck, the wild
monster's choice) comes from the seed and the turn number, so the same seed and
the same chosen moves always give the same battle. Auto-battle (/resolve) uses
the same turn function and picks the player's moves with auto_move().
"""

import hashlib
import math
import secrets
import string
from dataclasses import dataclass, field

from .catalogue import DEFAULT_MOVES, MOVES, Move

MAX_ROUNDS = 50
HP_FACTOR = 3  # battle HP = final HP x 3
BASE_POWER = 50  # a move of power 50 does the base damage
# key beats every element in its set; dark beats nothing, only fairy beats dark
BEATS = {
    "water": {"fire"},
    "fire": {"earth", "ice"},
    "earth": {"water", "lightning"},
    "ice": {"earth", "fairy"},
    "lightning": {"water", "ice"},
    "fairy": {"dark", "lightning"},
}
BONUS_WIN, BONUS_LOSE = 1.25, 0.80
SEED_ALPHABET = string.ascii_lowercase + string.digits
SEED_LENGTH = 16
TEAM, WILD = "team", "wild"


@dataclass(frozen=True)
class Fighter:
    monster_id: str
    elements: tuple[str, ...]
    hp: int       # final HP (before x3)
    attack: int
    defence: int
    speed: int = 0  # kept in the snapshot, but the team always acts first
    moves: tuple[str, ...] = DEFAULT_MOVES


@dataclass
class BattleState:
    """What is saved after every turn (the seed stays secret until the battle is over)."""
    seed: str
    turn: int = 0                 # turns played so far
    active: int = 0               # index of the team monster that is fighting
    team_hp: list[int] = field(default_factory=list)
    wild_hp: int = 0
    moves: list[str] = field(default_factory=list)   # the player's chosen moves, in order
    fainted_in: list[int] = field(default_factory=list)  # turn in which each team monster fainted
    last_turn: list[dict] = field(default_factory=list)  # what happened in the last turn

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    @staticmethod
    def from_dict(data: dict) -> "BattleState":
        return BattleState(**data)


@dataclass(frozen=True)
class BattleResult:
    won: bool
    rounds: int
    wild_hp_left: int            # battle HP, 0 if the wild monster was defeated
    team_defeated: int           # how many team monsters fainted
    defeated_in_round: list[int]  # round in which each fainted team monster went down
    moves: list[str] = field(default_factory=list)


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
    """x1.25 if the attacking element beats the defender's, x0.80 if it loses, else x1.00.

    With two elements, every pair is evaluated and the bonuses are averaged.
    """
    total = 0.0
    for a in attacker:
        for d in defender:
            if d in BEATS.get(a, ()):
                total += BONUS_WIN
            elif a in BEATS.get(d, ()):
                total += BONUS_LOSE
            else:
                total += 1.0
    return total / (len(attacker) * len(defender))


def move_bonus(move: Move, defender: "Fighter") -> float:
    return element_bonus((move.element,), defender.elements) if move.element else 1.0


def damage(attacker: Fighter, defender: Fighter, seed: str, rnd: int, side: str, move: Move | None = None) -> int:
    """Without a move: the base attack (power 50, the attacker's own elements)."""
    if move is None:
        power, bonus = BASE_POWER, element_bonus(attacker.elements, defender.elements)
    else:
        power, bonus = move.power, move_bonus(move, defender)
    raw = attacker.attack * power / BASE_POWER * bonus * luck(seed, rnd, side) * 100 / (100 + defender.defence)
    return max(1, round_half_up(raw))


def hits(move: Move, seed: str, rnd: int, side: str) -> bool:
    return unit(seed, f"{rnd}:{side}:hit") * 100 < move.accuracy


def final_stat(species_value: int, iv: int) -> int:
    return species_value + iv


def scale_wild(species: Fighter, enemy_scale: float) -> Fighter:
    return Fighter(
        species.monster_id, species.elements,
        round_half_up(species.hp * enemy_scale),
        round_half_up(species.attack * enemy_scale),
        round_half_up(species.defence * enemy_scale),
        round_half_up(species.speed * enemy_scale),
        species.moves,
    )


def start(team: list[Fighter], wild: Fighter, seed: str) -> BattleState:
    if not team:
        raise ValueError("a team needs at least one monster")
    return BattleState(seed=seed, team_hp=[f.hp * HP_FACTOR for f in team], wild_hp=wild.hp * HP_FACTOR)


def wild_move(wild: Fighter, seed: str, rnd: int) -> str:
    return wild.moves[math.floor(unit(seed, f"{rnd}:wild-move") * len(wild.moves)) % len(wild.moves)]


def auto_move(attacker: Fighter, defender: Fighter) -> str:
    """Auto-battle: the move with the best expected damage (first one on a tie)."""
    return max(attacker.moves, key=lambda m: MOVES[m].power * MOVES[m].accuracy * move_bonus(MOVES[m], defender))


def _effect(move: Move, defender: Fighter) -> str:
    bonus = move_bonus(move, defender)
    return "strong" if bonus > 1 else "weak" if bonus < 1 else "normal"


def play_turn(team: list[Fighter], wild: Fighter, state: BattleState, move_id: str) -> tuple[BattleState, str | None]:
    """Plays one turn and returns (new state, "won" | "lost" | None while the battle goes on).

    move_id must be one of the active monster's moves (the caller checks it and answers 422).
    """
    fighter = team[state.active]
    if move_id not in fighter.moves:
        raise ValueError(f"{fighter.monster_id} does not know {move_id}")
    s = BattleState.from_dict({**state.to_dict(), "team_hp": list(state.team_hp), "moves": [*state.moves, move_id],
                               "fainted_in": list(state.fainted_in), "last_turn": []})
    s.turn += 1
    rnd = s.turn
    chosen = {TEAM: move_id, WILD: wild_move(wild, s.seed, rnd)}
    result = None
    for side in (TEAM, WILD):  # the player's monster always acts first
        move = MOVES[chosen[side]]
        if side == TEAM:
            attacker, defender = team[s.active], wild
        else:
            attacker, defender = wild, team[s.active]
        event = {"side": side, "monster_id": attacker.monster_id, "move_id": move.move_id, "move_name": move.name,
                 "hit": hits(move, s.seed, rnd, side), "damage": 0, "effect": _effect(move, defender),
                 "fainted": False, "next_monster_id": None}
        if event["hit"]:
            event["damage"] = damage(attacker, defender, s.seed, rnd, side, move)
            if side == TEAM:
                s.wild_hp = max(0, s.wild_hp - event["damage"])
                event["fainted"] = s.wild_hp == 0
            else:
                s.team_hp[s.active] = max(0, s.team_hp[s.active] - event["damage"])
                if s.team_hp[s.active] == 0:
                    event["fainted"] = True
                    s.fainted_in.append(rnd)
                    if s.active + 1 < len(team):
                        s.active += 1
                        event["next_monster_id"] = team[s.active].monster_id
        s.last_turn.append(event)
        if s.wild_hp == 0:
            result = "won"
            break
        if len(s.fainted_in) == len(team):
            result = "lost"
            break
    if result is None and s.turn >= MAX_ROUNDS:
        result = "lost"  # no winner after 50 turns
    return s, result


def result_of(state: BattleState, won: bool) -> BattleResult:
    return BattleResult(won, state.turn, state.wild_hp, len(state.fainted_in), list(state.fainted_in),
                        list(state.moves))


def auto_play(team: list[Fighter], wild: Fighter, state: BattleState) -> tuple[BattleState, bool]:
    """Plays the remaining turns with auto_move() for the player. Returns (final state, won)."""
    while True:
        state, result = play_turn(team, wild, state, auto_move(team[state.active], wild))
        if result:
            return state, result == "won"


def simulate(team: list[Fighter], wild: Fighter, seed: str) -> BattleResult:
    """A whole auto-battle from the start."""
    state, won = auto_play(team, wild, start(team, wild, seed))
    return result_of(state, won)


# US-27: a challenge between two friends' teams (no player input: both sides auto-battle)
CHALLENGER, OPPONENT = "challenger", "opponent"


@dataclass(frozen=True)
class DuelResult:
    winner: str              # "challenger", "opponent" or "draw" (no winner after 50 turns)
    rounds: int
    challenger_defeated: int
    opponent_defeated: int


def duel(challenger: list[Fighter], opponent: list[Fighter], seed: str) -> DuelResult:
    """Same rules as an encounter: the challenger acts first, like the player does against a wild monster."""
    if not challenger or not opponent:
        raise ValueError("both teams need at least one monster")
    teams = {CHALLENGER: challenger, OPPONENT: opponent}
    hp = {side: [f.hp * HP_FACTOR for f in team] for side, team in teams.items()}
    active = {CHALLENGER: 0, OPPONENT: 0}
    for rnd in range(1, MAX_ROUNDS + 1):
        for side, other in ((CHALLENGER, OPPONENT), (OPPONENT, CHALLENGER)):
            attacker, defender = teams[side][active[side]], teams[other][active[other]]
            move = MOVES[auto_move(attacker, defender)]
            if not hits(move, seed, rnd, side):
                continue
            target = active[other]
            hp[other][target] = max(0, hp[other][target] - damage(attacker, defender, seed, rnd, side, move))
            if hp[other][target] == 0:
                if target + 1 == len(teams[other]):
                    return DuelResult(side, rnd, hp[CHALLENGER].count(0), hp[OPPONENT].count(0))
                active[other] += 1
                break  # the next monster comes in; it acts from the next turn
    return DuelResult("draw", MAX_ROUNDS, hp[CHALLENGER].count(0), hp[OPPONENT].count(0))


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
