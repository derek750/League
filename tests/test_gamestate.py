"""The situation, on made-up events."""

import numpy as np
import pytest

from ghostline import gamestate
from ghostline.gamestate import ALIVE, GONE, UNKNOWN, UPCOMING, Replay

SIDES = {"B": 0, "R": 1} | {f"b{i}": 0 for i in range(5)} | {f"r{i}": 1 for i in range(5)}


def event(clock, kind, target="", team=None, monster=None, seconds=None, type=None, seq=0):
    return {
        "clock_s": clock, "seq": seq, "kind": kind, "target_id": target, "team_id": team,
        "monster": monster, "seconds": seconds, "type": type or kind,
    }  # fmt: skip


def countdown(clock, monster, seconds):
    return event(clock, "countdown", monster=monster, seconds=seconds)


def dragon(clock, team, type="player-completed-slayCloudDrake"):
    return event(clock, "dragon", team=team, type=type)


def state(events, clock):
    replay = Replay(SIDES)
    for e in events:
        if e["clock_s"] <= clock:
            replay.apply(e)
    return replay.read(clock)


def test_nothing_is_known_about_a_monster_before_the_feed_says_anything():
    now = state([], 10)
    assert (now["dragon"], now["dragon_in"]) == (UNKNOWN, UNKNOWN)
    assert now["alive"] == [5, 5] and now["drakes"] == now["towers"] == [0, 0]


def test_a_countdown_counts_down_and_never_starts_before_the_game():
    for set_at in (-5, -198):
        events = [countdown(set_at, "cloudDrake", 300)]
        assert state(events, 260)["dragon_in"] == 40 and state(events, 260)["dragon"] == UPCOMING
        assert (state(events, 300)["dragon"], state(events, 300)["dragon_in"]) == (ALIVE, 0)


def test_the_spawn_event_comes_early_and_the_countdown_still_decides():
    events = [countdown(-5, "baron", 1500), event(1480, "spawn", monster="baron"), countdown(1480, "baron", -1500)]
    assert (state(events, 1490)["baron"], state(events, 1490)["baron_in"]) == (UPCOMING, 10)
    assert state(events, 1500)["baron"] == ALIVE


@pytest.mark.parametrize("countdown_first", [True, False])
def test_a_kill_starts_the_new_countdown_in_either_order(countdown_first):
    pair = [countdown(400, "oceanDrake", 300), dragon(400, "R")]
    events = [countdown(-5, "cloudDrake", 300), *(pair if countdown_first else pair[::-1])]
    now = state(events, 400)
    assert (now["dragon"], now["dragon_in"], now["drakes"]) == (UPCOMING, 300, [0, 1])


def test_a_monster_is_on_the_map_until_its_kill_is_listed():
    replay = Replay(SIDES)
    replay.apply(countdown(-5, "baron", 1200))
    replay.apply(countdown(1400, "baron", 360))  # the feed sets this one line before the kill
    assert replay.read(1400)["baron"] == ALIVE
    replay.apply(event(1400, "baron", team="B"))
    assert (replay.read(1400)["baron"], replay.read(1400)["baron_in"]) == (UPCOMING, 360)


def test_a_drake_without_a_countdown_is_upcoming_with_an_unknown_timer_until_it_appears():
    events = [countdown(-5, "cloudDrake", 300), dragon(400, "B")]
    assert (state(events, 500)["dragon"], state(events, 500)["dragon_in"]) == (UPCOMING, UNKNOWN)
    events.append(event(694, "spawn", monster="cloudDrake"))
    assert state(events, 694)["dragon_in"] == 6 and state(events, 700)["dragon"] == ALIVE


def test_elder_shares_the_pit_but_is_not_an_elemental_drake():
    events = [countdown(100, "elderDragon", 360), dragon(470, "B", "player-completed-slayElderDragon")]
    assert state(events, 465)["dragon"] == ALIVE
    assert state(events, 470)["drakes"] == [0, 0] and state(events, 470)["dragon"] == UPCOMING


def test_herald_leaves_when_killed_or_when_baron_takes_the_pit():
    events = [countdown(-5, "riftHerald", 960), countdown(-5, "baron", 1500)]
    assert state(events, 1000)["herald"] == ALIVE and state(events, 1485)["herald"] == GONE
    assert state([*events, event(1000, "herald", team="R")], 1000)["herald"] == GONE


def test_deaths_respawns_and_a_tower_that_came_back():
    events = [
        event(10, "kill", "r1"), event(10, "kill", "r2"), event(30, "respawn", "r1"),
        event(40, "tower", "blue-turret-base-1"), event(50, "tower", "red-turret-top-1"),
        event(60, "tower_respawn", "blue-turret-base-1"),
    ]  # fmt: skip
    assert state(events, 20)["alive"] == [5, 3] and state(events, 30)["alive"] == [5, 4]
    assert state(events, 55)["towers"] == [1, 1] and state(events, 60)["towers"] == [0, 1]


def test_build_fills_every_second_and_later_events_never_change_earlier_ones():
    games = [{"game_id": "g", "offset": 0, "duration_s": 100}, {"game_id": "h", "offset": 191, "duration_s": 100}]
    events = [countdown(-5, "cloudDrake", 300), event(20, "kill", "r0"), dragon(50, "B"), event(80, "tower", "red-turret-mid-1", "B")]
    sides = {"g": SIDES, "h": SIDES}
    whole = gamestate.build(400, games, {"g": events}, sides)
    early = gamestate.build(400, games, {"g": events[:2]}, sides)
    for name in ("status", "timer", "drakes", "alive", "towers"):
        assert np.array_equal(getattr(whole, name)[:50], getattr(early, name)[:50]), name
    took = lambda row, kind: whole.taken[row, gamestate.TAKEN.index(kind)].tolist()
    assert took(19, "kill") == [0, 0] and took(20, "kill") == [1, 0]  # blue killed a red player
    assert took(50, "dragon") == [1, 0] and took(80, "tower") == [1, 0]
    assert whole.read(100)["drakes"] == [1, 0] and whole.read(150)["drakes"] == [UNKNOWN, UNKNOWN]
    assert whole.read(191)["drakes"] == [0, 0] and whole.read(191)["dragon"] == UNKNOWN
    assert whole.last[[0, 100, 191]].tolist() == [100, 100, 291]
    assert whole.slice(191, 400).last[0] == 100


def test_the_game_state_never_reads_the_feed_it_is_graded_against():
    source = open(gamestate.__file__, encoding="utf-8").read()
    assert "ghostline.feed" not in source and "seriesState" not in source and "includesFullState" not in source
