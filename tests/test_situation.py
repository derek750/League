"""Asking for a situation, on two made-up games."""

from dataclasses import replace

import numpy as np
import polars as pl
import pytest

from ghostline import gamestate, sketch as sk, situation
from ghostline.search import Baseline, Index, clock, situation_line, takes
from ghostline.windows import OBSERVED, Timeline

SIDES = {"B": 0, "R": 1} | {f"b{i}": 0 for i in range(5)} | {f"r{i}": 1 for i in range(5)}
LENGTH = 200  # seconds per game
STARTS = list(range(0, 170, 5))  # as in real games, a window starts every 5 s


def event(clock, kind, target="", team=None, monster=None, seconds=None, gold=(None, None)):
    return {
        "clock_s": clock, "seq": 0, "kind": kind, "target_id": target, "team_id": team,
        "monster": monster, "seconds": seconds, "type": kind,
        "blue_gold": gold[0], "red_gold": gold[1],
    }  # fmt: skip


# Game a: dragon spawns at 100 and red takes it at 110, then blue answers with a tower.
# Game b: dragon spawns at 120 and blue takes it at 130. The next one has no countdown.
EVENTS = {
    "a": [
        event(-5, "countdown", monster="cloudDrake", seconds=100),
        event(110, "countdown", monster="oceanDrake", seconds=300),
        event(110, "dragon", team="R"),
        event(120, "tower", "red-turret-top-1"),
        event(140, "tower_respawn", "red-turret-top-1"),
    ],
    "b": [
        event(-5, "countdown", monster="cloudDrake", seconds=120),
        event(130, "dragon", team="B"),
    ],
}


def states_of(events=EVENTS):
    games = [{"game_id": g, "offset": i * LENGTH, "duration_s": LENGTH - 1} for i, g in enumerate("ab")]
    return gamestate.build(2 * LENGTH, games, events, {"a": SIDES, "b": SIDES})


@pytest.fixture
def world():
    rows = 2 * LENGTH
    rng = np.random.default_rng(1)
    uv = rng.uniform(0.2, 0.8, (rows, 10, 2)).astype(np.float16)
    timeline = Timeline(uv, np.full((rows, 10), OBSERVED, np.uint8), np.ones((rows, 10), bool))
    windows = pl.DataFrame({
        "row": STARTS + [s + LENGTH for s in STARTS], "start_s": STARTS * 2,
        "game_id": ["a"] * len(STARTS) + ["b"] * len(STARTS), "contains": [[]] * 2 * len(STARTS),
    })  # fmt: skip
    return timeline, Index(windows)


def ask(**fields):
    return sk.parse({"seconds": 15, **fields})


DRAWN = {"us": [{"role": "mid", "path": [[0.5, 0.5], [0.6, 0.6]]}]}


def found(world, s, k=20, states=None):
    timeline, index = world
    b = Baseline(timeline, index, states or states_of())
    match = b.match(s)
    return index.distinct(match.cost, index.allowed(s), k, match)


def test_without_a_situation_the_game_states_change_nothing(world):
    timeline, index = world
    s = ask(**DRAWN)
    assert np.array_equal(Baseline(timeline, index).costs(s), Baseline(timeline, index, states_of()).costs(s))


def test_the_situation_is_read_where_the_play_starts_not_where_the_window_does(world):
    # 25-35 s before the spawn is rows 65-75 in game a, inside the window that starts at 60.
    s = ask(**DRAWN, state={"dragon": {"status": "upcoming", "spawn_in_s": [25, 35]}})
    hits = found(world, s)
    assert hits and all(65 <= h.start <= 75 or 85 + LENGTH <= h.start <= 95 + LENGTH for h in hits)


def test_the_best_start_is_chosen_among_those_that_fit(world):
    timeline, index = world
    uv = timeline.uv.copy()
    uv[62, 2] = 0.1  # exactly the drawn spot, but too early for the situation
    uv[70, 2] = 0.11
    moved = Timeline(uv, timeline.state, timeline.alive)
    s = ask(us=[{"role": "mid", "path": [[0.1, 0.1]]}], state={"dragon": {"spawn_in_s": [25, 35]}})
    b = Baseline(moved, index, states_of())
    b.s = {**b.s, "speeds": [1.0], "time_slack_s": 0}
    match = b.match(s)
    best = index.distinct(match.cost, index.allowed(s), 1, match)[0]
    assert 65 <= best.start <= 75


@pytest.mark.parametrize(
    "by, game, kind, expected",
    [("them", "a", "dragon", True), ("us", "a", "dragon", False), ("either", "a", "dragon", True), ("neither", "a", "dragon", False)],
)
def test_who_took_it_is_seen_from_our_side(by, game, kind, expected):
    s = ask(outcomes=[{"kind": kind, "taken_by": by}])
    assert situation.happened(states_of(), s, 0, 15)[100] == expected  # view 0: we are blue


def test_a_trade_needs_both_and_swaps_with_the_side():
    states = states_of()
    trade = ask(outcomes=[{"kind": "dragon", "taken_by": "them"}, {"kind": "tower", "taken_by": "us"}])
    assert situation.happened(states, trade, 0, 20)[105]  # red took dragon, blue took the tower
    assert not situation.happened(states, trade, 1, 20)[105]
    swapped = ask(outcomes=[{"kind": "dragon", "taken_by": "us"}, {"kind": "tower", "taken_by": "them"}])
    assert situation.happened(states, swapped, 1, 20)[105]


def test_an_event_at_the_last_second_counts_and_one_at_the_first_does_not():
    states, s = states_of(), ask(outcomes=[{"kind": "dragon", "taken_by": "them"}])
    took = situation.happened(states, s, 0, 15)
    assert took[95] and took[109]  # 95 + 15 = 110
    assert not took[94]  # the play ends a second too soon
    assert not took[110]  # already taken when the play starts
    assert states.read(110)["drakes"] == [0, 1]


def test_an_outcome_never_reaches_into_the_next_game():
    took = situation.happened(states_of(), ask(outcomes=[{"kind": "dragon", "taken_by": "either"}]), 0, 300)
    assert took[0] and not took[LENGTH - 1]


def test_an_event_inside_the_window_but_outside_the_play_does_not_count(world):
    timeline, index = world
    s = ask(seconds=10, state={"dragon": {"status": "alive"}}, outcomes=[{"kind": "dragon", "taken_by": "them"}])
    starts = [h.start for h in found(world, s)]
    # 100 + 10 reaches the kill at 110. In game b it is blue that takes it, so red is "us" there.
    assert starts == [LENGTH + 120, 100]
    short = ask(seconds=9, state={"dragon": {"status": "alive"}}, outcomes=[{"kind": "dragon", "taken_by": "them"}])
    assert [h.start for h in found(world, short)] == [LENGTH + 121, 101]  # a second shorter must start later


def test_a_tower_that_respawned_is_standing_again():
    states = states_of()
    assert states.read(130)["towers"] == [0, 1] and states.read(140)["towers"] == [0, 0]


def test_an_unknown_timer_never_matches_and_the_line_says_so():
    states = states_of()
    row = LENGTH + 140  # game b, after a kill with no countdown
    assert states.read(row)["dragon"] == gamestate.UPCOMING
    assert not situation.fits(states, ask(state={"dragon": {"spawn_in_s": [0, 999]}}), 0)[row]
    assert situation.fits(states, ask(state={"dragon": {"status": "upcoming"}}), 0)[row]
    assert "Dragon timer unknown" in situation_line(states, row, 0, 140)


def test_a_live_dragon_never_matches_an_upcoming_one():
    fits = situation.fits(states_of(), ask(state={"dragon": {"spawn_in_s": [0, 30]}}), 0)
    assert fits[99] and not fits[100]


def test_drake_counts_swap_with_the_side():
    states, s = states_of(), ask(state={"them": {"elemental_drakes": 1}})
    assert situation.fits(states, s, 0)[150] and not situation.fits(states, s, 1)[150]
    assert "Drakes 0-1" in situation_line(states, 150, 0, 150) and "Drakes 1-0" in situation_line(states, 150, 1, 150)
    assert takes(states, 100, 130, 0, 0) == [f"{clock(110)} · They took dragon", f"{clock(120)} · We destroyed a tower"]


def test_nothing_drawn_lists_where_the_situation_begins_newest_game_first(world):
    s = ask(state={"dragon": {"status": "alive"}})
    hits = found(world, s)
    assert [h.start for h in hits] == [LENGTH + 120, 100]  # one per stretch, game b is newer
    later = found(world, ask(state={"dragon": {"status": "upcoming", "spawn_in_s": [0, 20]}}))
    assert [h.start for h in later] == [LENGTH + 100, 80]


def test_preferences_rank_closer_first_and_never_break_a_requirement(world):
    states = states_of()
    s = ask(state={"dragon": {"status": "upcoming"}}, prefer={"them": {"elemental_drakes": 1}})
    hits = found(world, s, states=states)
    counts = [states.read(h.start)["drakes"][1 - h.view] for h in hits]
    assert counts == sorted(counts, key=lambda c: abs(c - 1)) and counts[0] == 1
    assert all(states.read(h.start)["dragon"] == gamestate.UPCOMING for h in hits)


def test_with_equal_movement_the_closer_situation_ranks_higher(world):
    timeline, index = world
    still = Timeline(np.full_like(timeline.uv, 0.5), timeline.state, timeline.alive)
    states = states_of()
    s = ask(us=[{"role": "mid", "path": [[0.5, 0.5]]}], prefer={"them": {"elemental_drakes": 1}})
    b = Baseline(still, index, states)
    match = b.match(s)
    hits = index.distinct(match.cost, index.allowed(s), 20, match)
    away = [abs(states.read(h.start)["drakes"][1 - h.view] - 1) for h in hits]
    assert away == sorted(away) and away[0] == 0 and away[-1] == 1
    plain = b.match(replace(s, prefer={})).cost
    assert np.allclose(plain, plain.flat[0])  # movement alone couldn't tell them apart


@pytest.mark.parametrize(
    "bad",
    [
        {"stat": {}}, {"state": {"dragon": {"spawn_in": 30}}}, {"state": {"us": {"drakes": 2}}}, {"state": {"us": {"gold_lead": 2000}}},
        {"state": {"us": {"gold_lead": [3000, 1000]}}}, {"state": {"us": {"barons": -1}}}, {"state": {"gold_lead": [0, 1]}},
        {"state": {"dragon": {"status": "dead"}}}, {"state": {"dragon": {"status": "gone"}}},
        {"state": {"dragon": {"status": "alive", "spawn_in_s": 0}}}, {"state": {"them": {"elemental_drakes": [3, 2]}}},
        {"outcomes": [{"kind": "drake", "taken_by": "us"}]}, {"outcomes": [{"kind": "dragon", "by": "us"}]},
        {"prefer": {"dragon": {"status": "upcoming"}}}, {"us": [{"rol": "mid", "path": [[0.5, 0.5]]}]},
    ],
)  # fmt: skip
def test_misspelt_and_impossible_conditions_are_refused(bad):
    with pytest.raises(ValueError):
        sk.parse({**DRAWN, **bad})


def test_every_saved_sketch_still_loads():
    from ghostline import config

    assert len([sk.load(p) for p in (config.ROOT / "sketches").glob("*.json")]) == 20


def test_preferences_alone_find_the_close_moment_in_the_middle_of_a_game(world):
    states = states_of()
    hits = found(world, ask(prefer={"them": {"elemental_drakes": 1}}), k=4, states=states)
    # One drake only happens mid-game: after red takes it in game a, and blue in game b.
    assert [(h.start, h.view) for h in hits[:2]] == [(LENGTH + 130, 1), (110, 0)]
    assert all(states.read(h.start)["drakes"][1 - h.view] == 1 for h in hits[:2])


@pytest.mark.parametrize("wanted", [[20, 40], [0, 30]])
def test_a_live_monster_scores_nothing_for_a_preferred_timer(wanted):
    states = states_of()
    near = situation.closeness(states, ask(prefer={"dragon": {"spawn_in_s": wanted}}), 0)
    assert states.read(100)["dragon"] == gamestate.ALIVE and near[100] == 0
    assert near[100 - wanted[1]] == 1  # an upcoming one inside the range still matches fully


def test_nothing_drawn_keeps_a_situation_that_began_before_the_clock_range(world):
    # The dragon is up from 100 to 110 in game a, and from 120 to 130 in game b.
    hits = found(world, ask(state={"dragon": {"status": "alive"}}, clock=["2:03", "3:00"]))
    assert [h.start for h in hits] == [LENGTH + 123]  # the first second inside the range
    both = found(world, ask(state={"dragon": {"status": "alive"}}, clock=["1:42", "2:05"]))
    assert [h.start for h in both] == [LENGTH + 120, 102]


# Blue is 1,500 ahead from 50, red is 1,000 ahead from 70 and has the only Baron and inhibitor.
RICH = {
    "a": [
        event(50, "other", gold=(11500, 10000)), event(70, "other", gold=(12000, 13000)),
        event(72, "baron", team="R"), event(75, "inhibitor", "blue-inhibitor-mid"),
    ],
    "b": [],
}  # fmt: skip


def test_a_gold_lead_is_read_from_our_side_and_unknown_never_matches():
    states = states_of(RICH)
    ahead, behind = (ask(state={"us": {"gold_lead": pair}}) for pair in ([1000, 2000], [-2000, -1000]))
    theirs = ask(state={"them": {"gold_lead": [1000, 2000]}})
    assert situation.fits(states, ahead, 0)[60] and not situation.fits(states, ahead, 1)[60]
    assert situation.fits(states, behind, 1)[60] and situation.fits(states, theirs, 1)[60]
    assert situation.fits(states, behind, 0)[80] and situation.fits(states, theirs, 0)[80]
    anything = ask(state={"us": {"gold_lead": [-10**9, 10**9]}})
    assert not situation.fits(states, anything, 0)[49] and not situation.fits(states, anything, 1)[LENGTH + 60]


def test_a_preferred_gold_lead_fades_over_its_reach():
    near = lambda pair, view=0: situation.closeness(states_of(RICH), ask(prefer={"us": {"gold_lead": pair}}), view)
    assert near([1000, 2000])[60] == 1 and near([2500, 3000])[60] == 0.5 and near([4000, 5000])[60] == 0
    assert near([-2000, -1000], 1)[60] == 1 and near([-9000, 9000])[10] == 0  # unknown at 10


def test_what_each_team_has_is_asked_for_and_shown_from_our_side():
    states = states_of(RICH)
    s = ask(state={"them": {"barons": 1}, "us": {"inhibitors_down": 1, "grubs": 0}})
    assert situation.fits(states, s, 0)[75] and not situation.fits(states, s, 0)[74] and not situation.fits(states, s, 1)[75]
    ours, theirs = (situation_line(states, 75, view, 75) for view in (0, 1))
    assert "Gold -1.0k" in ours and "Inhibitors down 1-0" in ours and "Barons 0-1" in ours
    assert "Gold +1.0k" in theirs and "Inhibitors down 0-1" in theirs and "Barons 1-0" in theirs
    assert "Baron" not in situation_line(states, 60, 0, 60)  # nobody has one yet
    assert "Gold unknown" in situation_line(states, 40, 0, 40)
