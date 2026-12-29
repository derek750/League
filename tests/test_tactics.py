"""Component and tactic checks on invented movement, independent of game outcomes."""

import numpy as np
import polars as pl
import pytest

from ghostline import tactics as t


def phase(enemy, *, pit=None, cohesion=None, opposed=2, seen=5, source="measured", model=-1):
    enemy = np.array([enemy], float)
    pit = np.array([pit if pit is not None else [0] * 5], float)
    known = np.isfinite(pit)
    index = pl.DataFrame({
        "alive_count": [5], "enemy_near": [opposed], "enemy_alive": [5], "enemy_seen": [seen],
        "model_pit": [-1], "model_enemy": [model], "model_cohesion": [-1],
    })
    values = dict(start_distance=np.full((1, 5), 1400), end_distance=1400 - pit, pit=pit,
                  enemy=enemy, involved=np.ones_like(known),
                  displacement=np.maximum(abs(pit), abs(enemy)),
                  cohesion=np.array([cohesion if cohesion is not None else [0] * 5], float))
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
