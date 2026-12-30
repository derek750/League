import numpy as np
import polars as pl
import pytest

from ghostline.strategy import FEATURES, adjusted_rand, analyse, classify, describe, movements


def test_movement_summary_requires_enough_evidence_for_each_dimension():
    values = {name: np.ones((1, 3, 5)) for name in FEATURES}
    values["enemy"][0, 0, :3] = np.nan
    values["enemy"][0, 1, :2] = np.nan
    x = movements(values, 3)
    assert np.isnan(x[0, 0, 1])
    assert x[0, 1, 1] == 1
    active = np.array([[True, True, False]])
    assert classify(x, active, np.ones((1, 5))).tolist() == [[-1, 0, -1]]


def test_identical_pit_displacement_can_describe_different_actions():
    centres = np.array([[0, 0, 0, 100, 50], [0, 1500, 800, 1600, 400], [0, -1300, -500, 1450, 500]])
    assert classify(centres, np.ones(3, bool), centres).tolist() == [0, 1, 2]
    names = describe(centres)
    assert names[0] == "Local repositioning"
    assert "Advance" in names[1] and "Pull away" in names[2]


def test_fit_uses_distinct_training_phases_and_scores_masking_independently():
    index = pl.DataFrame({
        "game_id": list("abcdef"), "split": ["train"] * 4 + ["validation"] * 2,
    }).with_columns(pl.Series("visits", np.tile([-1, 0, 0], (6, 1))))
    x = np.zeros((6, 3, 5))
    x[:, 1] = 50000  # earlier slots never enter training
    x[::2, -1] = 100
    hidden = x.copy()
    hidden[4, -1] = np.nan
    hidden[5, -1] = 100
    options = dict(clusters=2, cluster_steps=8, restarts=2)
    report, ids = analyse(index, x, hidden, options, 9)
    assert (ids[:, 0] == -1).all()
    assert report["classified_validation"] == 2
    assert sum(s["hidden_lost"] for s in report["strategies"]) == 1
    assert sum(s["hidden_switched"] for s in report["strategies"]) == 1
    assert sorted(s["centre"][0] for s in report["strategies"]) == [0, 100]
    x[4:] = 1e6
    other, _ = analyse(index, x, hidden, options, 9)
    assert [s["centre"] for s in report["strategies"]] == [s["centre"] for s in other["strategies"]]


def test_partition_stability_ignores_permutations():
    y = np.array([0, 0, 1, 1])
    assert adjusted_rand(y, 1 - y) == 1
    assert adjusted_rand(y, np.array([0, 1, 0, 1])) == pytest.approx(-0.5)
    assert adjusted_rand(y[:1], y[:1]) is None
