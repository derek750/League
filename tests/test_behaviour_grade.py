import numpy as np
import polars as pl
import pytest

from ghostline.behaviour_grade import compare, sample


def test_review_uses_unique_validation_games_and_keeps_targeted_separate():
    index = pl.DataFrame({
        "game_id": [str(i // 2) for i in range(100)],
        "split": ["train"] * 20 + ["validation"] * 80,
        "geometry": np.arange(100) % 4,
    })
    tactic = np.tile(np.arange(100)[:, None] % 4, (1, 3))
    picked = sample(index, tactic, 24, 7)
    assert len({i // 2 for i in picked}) == 24
    assert min(picked) >= 20
    assert list(picked.values()).count("random") == 12
    assert picked == sample(index, tactic, 24, 7)


def test_human_review_keeps_abstention_out_of_confusion_matrix():
    key = dict(ids=np.array(["a", "b"]), group=np.array(["random", "targeted"]),
               usable=np.array([[True, True, False], [True, True, True]]),
               rules_tactic=np.array([[1, -1, -1], [2, 3, 0]]))
    answers = {"a": ["turn", "back_off", None], "b": ["turn", "unclear", "other"]}
    report = compare(answers, key)
    rules = report["random"]["models"]["rules_tactic"]
    assert rules["coverage"] == 0.5 and rules["accuracy"] == 1
    assert report["targeted"]["models"]["rules_tactic"]["accuracy"] == 0
    assert report["targeted"]["human"]["unclear"] == 1
    with pytest.raises(ValueError):
        compare({"a": answers["a"]}, key)
    with pytest.raises(ValueError):
        compare(answers | {"a": ["unknown"] * 3}, key)
