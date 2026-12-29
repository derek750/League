"""Component and tactic checks on invented movement, independent of game outcomes."""

import numpy as np
import polars as pl
import pytest

from ghostline import tactics as t


def phase(enemy, *, pit=None, cohesion=None, opposed=2, seen=5, source="measured", model=-1, spread=1000, **facts):
    enemy = np.array([enemy], float)
    pit = np.array([pit if pit is not None else [0] * 5], float)
    known = np.isfinite(pit)
    index = pl.DataFrame({
        "enemy_near": [opposed], "enemy_alive": [5], "enemy_seen": [seen],
        "model_pit": [-1], "model_enemy": [model], "model_cohesion": [-1],
        **{k: [v] for k, v in (dict(alive_count=5, up=True, took=False, own_deaths=0, enemy_deaths=0, early_deaths=0, ultimates=0, ultimates_unplaced=0) | facts).items()},
    })
    values = dict(start_distance=np.full((1, 5), 1400), end_distance=1400 - pit, pit=pit,
                  enemy=enemy, involved=np.ones_like(known),
                  displacement=np.maximum(abs(pit), abs(enemy)),
                  cohesion=np.array([cohesion if cohesion is not None else [0] * 5], float),
                  spread=np.full((1, 5), float(spread)))
    return t.evaluate(index, values, source=source).row(0, named=True)


def test_partial_turn_inside_pit_matches_overlapping_parents():
    row = phase([1000, 900, 0, 100, -100])
    for name in ["contest", "partial_turn", "turn", "engage", "hold", "maintain_control"]:
        assert row["is_" + name] == t.YES
    assert row["is_full_turn"] == row["is_leaving"] == row["is_majority_turn"] == t.NO
    assert "3 held position" in t.evidence(row, ["turn"])
    assert t.catalogue()["tactics"]["turn"]["any"] == ("partial_turn", "full_turn", "majority_turn")


def test_all_closing_cannot_also_be_support():
    row = phase([900] * 5)
    assert row["is_full_turn"] == row["is_turn"] == t.YES
    assert row["is_partial_turn"] == row["is_anchored"] == t.NO
    assert row["is_hold"] == t.YES
    assert "5/5 tracked near at both ends" in t.evidence(row, ["hold"])


def test_hold_requires_continuous_tracks_near_at_both_ends():
    assert phase([0] * 5, pit=[-1800] * 3 + [0, 0])["is_hold"] == t.NO
    assert phase([np.nan] * 5, pit=[np.nan] * 3 + [0, 0])["is_hold"] == t.UNKNOWN


def test_unknown_is_distinct_from_contradiction():
    unknown = phase([np.nan] * 5, pit=[np.nan] * 5)
    assert unknown["is_turn"] == unknown["is_disengage"] == t.UNKNOWN
    assert "insufficient" in t.evidence(unknown, ["disengage"])
    absent = phase([np.nan] * 5, pit=[np.nan] * 5, opposed=0)
    assert absent["is_turn"] == absent["is_disengage"] == t.NO
    assert phase([900] * 5, opposed=1, seen=2)["is_full_turn"] == t.UNKNOWN
    assert phase([900] * 5, opposed=1, seen=5)["is_full_turn"] == t.NO


def test_one_missing_player_cannot_fill_two_roles():
    row = phase([0, -900, -900, -900, np.nan], pit=[0, 0, 0, 0, np.nan])
    assert row["is_partial_turn"] == t.NO
    row = phase([0, -900, -900, -900, np.nan], pit=[0, -900, 0, 0, np.nan])
    assert row["is_split"] == t.NO
    row = phase([0, 0, -900, -900, np.nan], pit=[0, 0, 0, 0, np.nan])
    assert row["is_partial_turn"] == t.UNKNOWN


@pytest.mark.parametrize("change,child", [
    (-650, "dispersed_retreat"), (10, "coordinated_retreat"), (750, "regrouping_retreat"),
])
def test_retreat_family(change, child):
    row = phase([-800] * 5, pit=[-1800] * 5, cohesion=[change] * 5)
    assert row["is_disengage"] == row["is_back_off"] == row["is_" + child] == t.YES
    assert row["is_hold"] == row["is_turn"] == t.NO


def test_outward_and_inward_are_independent_of_enemy_motion():
    row = phase([0] * 5, pit=[-800, -800, -800, 0, 0])
    assert row["is_leaving"] == row["is_split"] == row["is_break_away"] == t.YES
    assert row["is_back_off"] == t.NO
    assert phase([0] * 5, pit=[500] * 5)["is_pit_steady"] == t.YES


def test_multitask_cannot_override_missing_tracks_or_invent_subgroups():
    row = phase([800, 900, -900, -800, 0], source="multitask", model=2)
    assert row["is_closing"] == t.YES
    assert row["is_partial_turn"] == t.NO
    assert "model estimated closing" in t.evidence(row, ["closing"])
    assert phase([np.nan] * 5, source="multitask", model=2)["is_closing"] == t.UNKNOWN


def test_backing_off_is_a_choice():
    """Leaving after a death, or with the objective already taken, is another thing."""
    left = phase([-800] * 5)
    assert left["is_back_off"] == left["is_fall_back"] == t.YES and left["is_forced_retreat"] == t.NO
    died = phase([-800] * 5, own_deaths=1, early_deaths=1)
    assert died["is_forced_retreat"] == died["is_fall_back"] == died["is_disengage"] == t.YES and died["is_back_off"] == t.NO
    assert "1 own deaths just before" in t.evidence(died, ["forced_retreat"])
    late = phase([-800] * 5, own_deaths=1)  # someone was caught while the team was already leaving
    assert late["is_back_off"] == late["is_lost_player"] == t.YES and late["is_forced_retreat"] == t.NO
    took = phase([-800] * 5, took=True)
    assert took["is_back_off"] == t.NO and took["is_fall_back"] == t.YES


def test_running_onto_the_pit_is_not_a_retreat():
    """The nearest opponent can be behind a team that moves in."""
    onto = phase([-1500] * 5, pit=[1300, 1200, 900, 1000, 0])
    assert onto["is_withdrawing"] == t.YES and onto["is_fall_back"] == onto["is_back_off"] == onto["is_disengage"] == t.NO
    assert phase([-1500] * 5, pit=[1300, 0, 0, 0, 0])["is_back_off"] == t.YES  # one player doesn't decide it
    assert phase([-1500] * 5, pit=[np.nan] * 3 + [0, 0])["is_fall_back"] == t.UNKNOWN


def test_clips_join_into_fights_and_are_followed_forward():
    def clip(turn=t.NO, hold=t.NO, took=False):
        return {"is_turn": turn, "is_hold": hold, "took": took}

    fights = t.follow({10: clip(), 15: clip(turn=t.YES), 20: clip(), 60: clip(), 101: clip(hold=t.YES)})
    assert [fights[s][:2] for s in (10, 20, 60, 101)] == [(10, 70), (10, 70), (10, 70), (101, 111)]  # 30 s apart joins, 31 doesn't
    assert fights[10].stayed_away == t.YES  # the turn at 15 overlaps the clip at 10, so it isn't later
    assert t.follow({10: clip(), 20: clip(hold=t.YES)})[10].stayed_away == t.NO
    assert t.follow({10: clip(), 20: clip(took=True)})[10].stayed_away == t.NO
    assert t.follow({10: clip(), 20: clip(turn=t.UNKNOWN)})[10].stayed_away == t.UNKNOWN
    assert t.follow({10: clip(), 20: clip(turn=t.UNKNOWN), 30: clip(turn=t.YES)})[10].stayed_away == t.NO


def test_a_fight_needs_a_death_and_both_teams():
    assert phase([0] * 5)["is_fight"] == t.NO
    assert phase([0] * 5, enemy_deaths=1)["is_fight"] == phase([0] * 5, own_deaths=2)["is_fight"] == t.YES
    assert phase([0] * 5, enemy_deaths=1, opposed=0)["is_fight"] == t.NO


@pytest.mark.parametrize("spread, change, grouped, scattered", [
    (1000, 0, t.YES, t.NO), (2000, 0, t.NO, t.NO), (3500, 0, t.NO, t.YES),
    (2000, 1000, t.NO, t.NO),  # it only became grouped
    (1400, -400, t.NO, t.NO),  # and here it stopped being grouped
])  # fmt: skip
def test_how_far_apart_is_separate_from_how_that_changes(spread, change, grouped, scattered):
    row = phase([0] * 5, spread=spread, cohesion=[change] * 5)
    assert (row["is_grouped"], row["is_scattered"]) == (grouped, scattered)


def test_spacing_is_unknown_without_tracks():
    row = phase([0] * 5, spread=np.nan)
    assert row["is_grouped"] == row["is_scattered"] == t.UNKNOWN
    assert "insufficient evidence for grouped" in t.evidence(row, ["grouped"])


def test_objective_numbers_and_ultimates():
    row = phase([0] * 5, up=False, ultimates_unplaced=1)
    assert row["is_before_spawn"] == t.YES and row["is_objective_up"] == t.NO
    assert row["is_used_ultimates"] == t.UNKNOWN
    assert phase([0] * 5, ultimates=1)["is_used_ultimates"] == t.YES
    assert row["is_numbers_up"] == row["is_numbers_down"] == t.NO
    behind = phase([0] * 5, alive_count=4)
    assert behind["is_numbers_down"] == t.YES and "4 v 5 alive" in t.evidence(behind, ["numbers_down"])
