import numpy as np
import polars as pl

from ghostline.evaluate import _auc, precision, rank_of, with_length
from ghostline.search import Hit, Index
from ghostline.sketch import Drawn, Sketch

INDEX = Index(pl.DataFrame({"row": [0, 5, 100], "start_s": [0, 5, 100], "game_id": ["a", "a", "b"], "contains": [[]] * 3}))
ITEM = {"game": INDEX.game[0], "view": 0, "play": (10, 30)}


def test_a_hit_must_be_the_same_game_side_and_time():
    hits = [Hit(2, 0, 0.0), Hit(0, 1, 0.1), Hit(1, 0, 0.2)]
    assert rank_of(hits, INDEX, ITEM) == 3
    assert rank_of(hits[:2], INDEX, ITEM) is None
    assert rank_of([Hit(1, 0, 0.0)], INDEX, {**ITEM, "play": (0, 10)}) is None  # covers only half the play


def test_precision_counts_shared_moments_for_both_and_missing_ones_as_wrong():
    key = [{"sketch": "s", "image": 1, "baseline": 1, "encoder": 2}, {"sketch": "s", "image": 2, "encoder": 1}, {"sketch": "s", "image": 3, "baseline": 2}]
    grades = [{"sketch": "s", "image": str(i), "similar": v} for i, v in ((1, "1"), (2, "Yes"), (3, "0"))]
    p = precision(grades, key, 4)
    assert p == {"baseline": {"s": 0.25}, "encoder": {"s": 0.5}}


def test_auc():
    truth = np.array([False, False, True, True])
    assert _auc(np.array([1, 2, 3, 4.0]), truth) == 1 and _auc(np.array([4, 3, 2, 1.0]), truth) == 0


def test_a_sketch_of_the_wrong_length_keeps_its_places_and_fits_a_window():
    item = {"sketch": Sketch("s", [Drawn(0, [(0, 0.1, 0.2), (24, 0.3, 0.4)])], 24), "view": 1}
    half, long = with_length(item, 0.5), with_length(item, 1.5)
    assert half["sketch"].seconds == 12 and half["sketch"].players[0].points[1] == (12, 0.3, 0.4) and half["view"] == 1
    assert long["sketch"].seconds == 30 and long["sketch"].players[0].points[1][0] == 30
    assert item["sketch"].seconds == 24
