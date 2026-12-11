"""The battle rules (docs/EncounterRules.md), including the worked example of section 9."""

import pytest

from app.battle import (
    Fighter,
    damage,
    element_bonus,
    luck,
    new_seed,
    roll_reward,
    round_half_up,
    scale_wild,
    simulate,
    unit,
)
from app.catalogue import moves_of

# section 9: Duskfang at difficulty 1.5 against Flameling, Aquaris, Stonehorn with IVs
DUSKFANG = scale_wild(Fighter("mon-011", ("dark",), 65, 90, 50, 80, tuple(moves_of("mon-011"))), 1.5)
TEAM = [
    Fighter("mon-001", ("fire",), 60 + 4, 70 + 2, 40 + 1, 75, tuple(moves_of("mon-001"))),
    Fighter("mon-002", ("water",), 70 + 1, 55 + 6, 60 + 3, 50, tuple(moves_of("mon-002"))),
    Fighter("mon-003", ("earth",), 80 + 7, 45 + 0, 80 + 5, 25, tuple(moves_of("mon-003"))),
]
WIN_SEED, LOSE_SEED = "a1b2c3d4e5f60004", "0000000000000005"


def test_difficulty_scaling_example():
    assert (DUSKFANG.hp, DUSKFANG.attack, DUSKFANG.defence) == (98, 135, 75)  # 97.5 rounds up
    assert DUSKFANG.speed == 120 and DUSKFANG.moves == ("rush", "shade-claw", "night-bite", "void-pulse")


def test_rounding_half_goes_up():
    assert [round_half_up(x) for x in (97.5, 43.2, 0.5, 1.49)] == [98, 43, 1, 1]


def test_fairy_ice_and_lightning_bonuses():
    assert element_bonus(("fairy",), ("dark",)) == 1.25 and element_bonus(("dark",), ("fairy",)) == 0.80
    assert element_bonus(("ice",), ("fairy",)) == 1.25 and element_bonus(("fire",), ("ice",)) == 1.25
    assert element_bonus(("lightning",), ("water",)) == 1.25 and element_bonus(("earth",), ("lightning",)) == 1.25
    assert element_bonus(("lightning",), ("earth",)) == 0.80


def test_no_two_elements_beat_each_other():
    from app.battle import BEATS
    assert all(a not in BEATS.get(d, ()) for a, beaten in BEATS.items() for d in beaten)


def test_every_new_species_has_its_own_moves():
    from app.catalogue import ENCOUNTERS, SPECIES_MOVES
    assert all(e.wild_monster_id in SPECIES_MOVES for e in ENCOUNTERS)


def test_element_bonuses():
    assert element_bonus(("water",), ("fire",)) == 1.25
    assert element_bonus(("fire",), ("water",)) == 0.80
    assert element_bonus(("fire",), ("earth",)) == 1.25
    assert element_bonus(("earth",), ("water",)) == 1.25
    assert element_bonus(("fire",), ("fire",)) == 1.0
    assert element_bonus(("dark",), ("fire",)) == 1.0 and element_bonus(("fire",), ("dark",)) == 1.0
    # two elements: the bonuses are averaged
    assert element_bonus(("fire", "dark"), ("earth",)) == pytest.approx(1.125)
    assert element_bonus(("water",), ("fire", "dark")) == pytest.approx(1.125)


def test_damage_example_and_minimum():
    # attack 72, bonus 1.00, luck 1.05, defence 75 -> 43.2 -> 43 (using a seed whose luck we read back)
    attacker = Fighter("a", ("dark",), 10, 72, 10)
    defender = Fighter("b", ("dark",), 10, 10, 75)
    seed = "a1b2c3d4e5f60718"
    expected = round_half_up(72 * luck(seed, 1, "team") * 100 / 175)
    assert damage(attacker, defender, seed, 1, "team") == expected
    weak = Fighter("w", ("dark",), 10, 1, 10)
    tank = Fighter("t", ("dark",), 10, 10, 10_000)
    assert damage(weak, tank, seed, 1, "team") == 1  # never below 1


def test_random_values_come_from_the_seed():
    assert unit("a1b2c3d4e5f60718", "1:team") == unit("a1b2c3d4e5f60718", "1:team")
    assert unit("a1b2c3d4e5f60718", "1:team") != unit("a1b2c3d4e5f60718", "1:enemy")
    assert all(0.85 <= luck("0123456789abcdef", r, s) <= 1.15 for r in range(1, 20) for s in ("team", "enemy"))


def test_worked_example_win():
    result = simulate(TEAM, DUSKFANG, WIN_SEED)
    assert result.won and result.rounds == 6
    assert result.defeated_in_round == [4]  # Flameling in turn 4, Aquaris wins in turn 6
    assert result.team_defeated == 1 and result.wild_hp_left == 0
    # auto-battle picks each monster's strongest expected move
    assert result.moves == ["blaze-lunge"] * 4 + ["riptide"] * 2


def test_worked_example_reward_rolls():
    reward = roll_reward("a1b2c3d4e5f60718")
    assert (reward.iv_hp, reward.iv_attack, reward.iv_defence, reward.gender) == (0, 10, 1, "female")


def test_worked_example_loss():
    result = simulate(TEAM, DUSKFANG, LOSE_SEED)
    assert not result.won and result.rounds == 9
    assert result.defeated_in_round == [3, 6, 9]
    assert result.wild_hp_left == 58


def test_same_seed_same_result():
    assert simulate(TEAM, DUSKFANG, LOSE_SEED) == simulate(TEAM, DUSKFANG, LOSE_SEED)


def test_no_winner_after_50_rounds_is_a_loss():
    wall = Fighter("wall", ("dark",), 100_000, 1, 10_000)
    result = simulate([wall], Fighter("w", ("dark",), 100_000, 1, 10_000), "a1b2c3d4e5f60718")
    assert not result.won and result.rounds == 50


def test_empty_team_is_refused():
    with pytest.raises(ValueError):
        simulate([], DUSKFANG, "a1b2c3d4e5f60718")


def test_new_seed_has_16_letters_and_digits():
    seeds = {new_seed() for _ in range(50)}
    assert len(seeds) == 50
    assert all(len(s) == 16 and s.isalnum() and s == s.lower() for s in seeds)


# turn by turn (US-22)
from app.battle import HP_FACTOR, auto_move, play_turn, start  # noqa: E402


def test_start_gives_everyone_full_battle_hp():
    state = start(TEAM, DUSKFANG, LOSE_SEED)
    assert state.turn == 0 and state.active == 0 and state.moves == []
    assert state.team_hp == [f.hp * HP_FACTOR for f in TEAM] and state.wild_hp == 98 * HP_FACTOR


def test_a_move_the_active_monster_does_not_know_is_refused():
    with pytest.raises(ValueError):
        play_turn(TEAM, DUSKFANG, start(TEAM, DUSKFANG, LOSE_SEED), "deluge")  # a water move, Flameling is first


def test_one_turn_records_both_moves_and_the_team_goes_first():
    state, result = play_turn(TEAM, DUSKFANG, start(TEAM, DUSKFANG, LOSE_SEED), "spark-burst")
    assert result is None and state.turn == 1 and state.moves == ["spark-burst"]
    sides = [e["side"] for e in state.last_turn]
    assert sides == ["team", "wild"]  # even though Duskfang (speed 120) is faster than Flameling (75)
    team_event = state.last_turn[0]
    assert team_event["move_id"] == "spark-burst" and team_event["monster_id"] == "mon-001"
    assert state.wild_hp == 98 * HP_FACTOR - team_event["damage"]


def test_the_team_goes_first_even_when_slower():
    slow = [Fighter("slow", ("dark",), 100, 10, 10, 1, ("strike",))]
    state, _ = play_turn(slow, DUSKFANG, start(slow, DUSKFANG, LOSE_SEED), "strike")
    assert state.last_turn[0]["side"] == "team"


def test_turns_are_repeatable_with_the_same_seed_and_moves():
    a, _ = play_turn(TEAM, DUSKFANG, start(TEAM, DUSKFANG, WIN_SEED), "rush")
    b, _ = play_turn(TEAM, DUSKFANG, start(TEAM, DUSKFANG, WIN_SEED), "rush")
    assert a == b


def test_a_fainted_monster_is_replaced_by_the_next_one():
    glass = [Fighter("glass", ("dark",), 1, 10, 0, 1, ("strike",)), TEAM[1]]
    state, result = play_turn(glass, DUSKFANG, start(glass, DUSKFANG, WIN_SEED), "strike")
    assert [e["side"] for e in state.last_turn] == ["team", "wild"]  # it still acts first
    hit = state.last_turn[1]
    assert hit["hit"]  # with this seed the wild monster hits in turn 1
    assert result is None and state.active == 1 and state.fainted_in == [1]
    assert hit["fainted"] and hit["next_monster_id"] == "mon-002"


def test_the_battle_is_won_when_the_wild_monster_falls():
    weak_wild = Fighter("weak", ("dark",), 1, 1, 0, 0, ("strike",))
    state, result = play_turn(TEAM, weak_wild, start(TEAM, weak_wild, LOSE_SEED), "spark-burst")
    assert result == "won" and state.wild_hp == 0


def test_auto_move_prefers_the_strongest_expected_damage():
    # Aquaris against fire-type: water moves get x1.25, Riptide 75 x 85% beats Splash Jet 55 x 100%
    fire = Fighter("f", ("fire",), 10, 10, 10)
    assert auto_move(TEAM[1], fire) == "riptide"


# US-27: duel between two teams
def test_duel_is_decided_by_the_seed_and_a_stronger_team_wins():
    from app.battle import duel
    weak = [Fighter("mon-006", ("earth",), 40, 20, 30, 20, tuple(moves_of("mon-006")))]
    first, second = duel(TEAM, weak, WIN_SEED), duel(TEAM, weak, WIN_SEED)
    assert first == second  # same seed, same result
    assert first.winner == "challenger" and first.opponent_defeated == 1
    assert duel(weak, TEAM, WIN_SEED).winner == "opponent"


def test_duel_needs_two_teams():
    from app.battle import duel
    with pytest.raises(ValueError):
        duel(TEAM, [], WIN_SEED)
