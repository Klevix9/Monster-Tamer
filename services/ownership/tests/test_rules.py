"""Tests for the team rules."""

import uuid

from app.rules import TEAM_MAX_SIZE, check_team


def ids(n):
    return [uuid.uuid4() for _ in range(n)]


def rules(violations):
    return [v.rule for v in violations]


def test_valid_team_has_no_violations():
    team = ids(3)
    assert check_team(team, set(team)) == []


def test_smallest_and_biggest_team_are_ok():
    one, four = ids(1), ids(TEAM_MAX_SIZE)
    assert check_team(one, set(one)) == []
    assert check_team(four, set(four)) == []


def test_empty_team_is_too_small():
    assert rules(check_team([], set())) == ["team_size"]


def test_five_monsters_is_too_many():
    team = ids(TEAM_MAX_SIZE + 1)
    assert rules(check_team(team, set(team))) == ["team_size"]


def test_monster_not_owned():
    team = ids(2)
    violations = check_team(team, {team[0]})
    assert rules(violations) == ["not_owned"]
    assert str(team[1]) in violations[0].message


def test_same_monster_twice():
    a = uuid.uuid4()
    assert rules(check_team([a, a], {a})) == ["duplicate_member"]


def test_same_monster_three_times_is_one_violation():
    a = uuid.uuid4()
    assert rules(check_team([a, a, a], {a})) == ["duplicate_member"]


def test_every_broken_rule_is_listed():
    a = uuid.uuid4()
    team = [a, a] + ids(4)
    found = set(rules(check_team(team, {a})))
    assert found == {"team_size", "duplicate_member", "not_owned"}
