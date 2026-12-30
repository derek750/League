import json

import numpy as np
import polars as pl
import pytest

from ghostline.behaviour_models import CLASSES, experiment, score
from ghostline.behaviour_trial import profiles, sequence

OPTIONS = dict(clusters=2, cluster_steps=5, hidden=8, epochs=3, batch_size=32, learning_rate=0.01)


def test_sequence_uses_one_context_and_preserves_insufficient_phases():
    index = pl.DataFrame({
        "window": [2, 3, 4], "game_id": ["g"] * 3, "split": ["validation"] * 3,
        "end_s": [30, 35, 40], "side": [0] * 3,
    }).with_columns(pl.Series("visits", np.array([[0, 0, 0], [0, 0, 0], [0, 0, -1]])))
    keep = np.array([True, False, True])
    target = {"tactic": np.array([[0, 1, 2], [2, 3, -1]])}
    calls = {"geometry_joint_tactic": target["tactic"].copy()}
    table, metrics = sequence(index, keep, index["visits"].to_numpy() >= 0, calls, target)
    assert table.select("phase_s", "geometry_joint_tactic").rows() == [(20, 2), (25, -1)]
    assert metrics["geometry_joint_tactic"]["support"] == [0, 0, 1, 0]


def test_profiles_preserve_phase_order_and_exclude_validation():
    x = np.zeros((2, 3, 5))
    x[0, 0] = np.nan
    x[0, 2] = 3
    x[1] = 10000
    values = dict.fromkeys(("pit", "enemy", "cohesion", "spread", "known", "observed"), x)
    result = profiles(values, np.array([0, 0]), np.array([True, False]))
    assert result[0]["pit"] == [None, 0, 3]


def test_metrics_ignore_unknowns_and_macro_averages_classes_with_support():
    metrics = score(np.array([0, 0, 0, 1, -1]), np.array([0, 1, 0, 1, 2]), 3)
    assert metrics["support"] == [3, 1, 0]
    assert metrics["confusion"] == [[2, 1, 0], [0, 1, 0], [0, 0, 0]]
    assert metrics["macro_f1"] == pytest.approx((4 / 5 + 2 / 3) / 2)
    assert metrics["accuracy"] == 0.75
    assert metrics["coverage"] == 0.8
    assert score(np.array([-1]), np.array([2]), 3)["macro_f1"] is None


def test_same_inputs_all_models_and_masked_targets():
    rows = np.arange(24)
    train = rows < 16
    features = np.column_stack([rows % 3, rows % 4, rows * 0])
    targets = {t: (rows[:, None] + np.arange(3)) % k for t, k in CLASSES.items()}
    targets["tactic"][::3, 1] = -1
    targets["enemy"][:16] = -1
    predictions = {}
    inputs = {"geometry": features, "encoder": features}
    report, ids = experiment(inputs, targets, train, ~train, OPTIONS, 7, predictions=predictions)
    json.dumps(report, allow_nan=False)
    geometry = report["geometry"]
    assert geometry == report["encoder"]
    assert np.array_equal(ids["geometry"], ids["encoder"])
    assert set(geometry["direct"]) == {"tactic"}
    assert set(geometry["multitask"]) == {"pit", "cohesion"}
    assert set(geometry["joint"]) == {"pit", "cohesion", "tactic"}
    assert geometry["joint"]["tactic"]["coverage"] == 22 / 24
    assert geometry["joint"]["pit"]["coverage"] == 1
    assert report["majority"]["pit"]["train_support"] == [16, 16, 16]
    assert not predictions["majority_pit"].any()
    calls = predictions["geometry_joint_tactic"]
    assert all(p.shape == (len(rows), 3) for p in predictions.values())
    assert score(targets["tactic"][~train].ravel(), calls[~train].ravel(), 4) == geometry["joint"]["tactic"]


def test_clusters_fit_training_only_and_allow_unlabelled_data():
    x = np.array([0, 1, 99, 100, 102, 103], dtype=float)[:, None]
    train = np.arange(len(x)) < 4
    targets = {t: np.full(len(x), -1) for t in CLASSES}
    for value in [103, 1e8]:
        x[-1] = value
        report, ids = experiment({"geometry": x}, targets, train, ~train, OPTIONS, 7)
        a, b, c, d, e, f = ids["geometry"]
        assert a == b and a != c and c == d == e == f
        assert all(train[i] for i in report["geometry"]["clusters"]["representative"])
        assert report["geometry"]["direct"] == {}
    with pytest.raises(ValueError, match="disjoint"):
        experiment({"geometry": x}, targets, train, train, OPTIONS, 7)
