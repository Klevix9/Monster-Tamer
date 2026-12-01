"""The battle rules (docs/EncounterRules.md), including the worked example of section 9."""

import pytest

from app.battle import (
    Fighter, damage, element_bonus, luck, new_seed, roll_reward, round_half_up, scale_wild, simulate, unit,
)

# section 9: Duskfang at difficulty 1.5 against Flameling, Aquaris, Stonehorn with IVs
DUSKFANG = scale_wild(Fighter("mon-011", ("dark",), 65, 90, 50), 1.5)
TEAM = [
    Fighter("mon-001", ("fire",), 60 + 4, 70 + 2, 40 + 1),
    Fighter("mon-002", ("water",), 70 + 1, 55 + 6, 60 + 3),
    Fighter("mon-003", ("earth",), 80 + 7, 45 + 0, 80 + 5),
]


def test_difficulty_scaling_example():
    assert (DUSKFANG.hp, DUSKFANG.attack, DUSKFANG.defence) == (98, 135, 75)  # 97.5 rounds up


def test_rounding_half_goes_up():
    assert [round_half_up(x) for x in (97.5, 43.2, 0.5, 1.49)] == [98, 43, 1, 1]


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
    result = simulate(TEAM, DUSKFANG, "a1b2c3d4e5f60718")
    assert result.won and result.rounds == 9
    assert result.defeated_in_round == [3, 6]  # Flameling after 3 rounds, Aquaris 3 rounds later
    assert result.team_defeated == 2 and result.wild_hp_left == 0


def test_worked_example_reward_rolls():
    reward = roll_reward("a1b2c3d4e5f60718")
    assert (reward.iv_hp, reward.iv_attack, reward.iv_defence, reward.gender) == (0, 10, 1, "female")


def test_worked_example_loss():
    result = simulate(TEAM, DUSKFANG, "0123456789abcdef")
    assert not result.won and result.rounds == 9
    assert result.defeated_in_round == [2, 5, 9]
    assert result.wild_hp_left == 17


def test_same_seed_same_result():
    assert simulate(TEAM, DUSKFANG, "0123456789abcdef") == simulate(TEAM, DUSKFANG, "0123456789abcdef")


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
