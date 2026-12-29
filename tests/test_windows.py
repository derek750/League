import numpy as np
import polars as pl

from ghostline.windows import INTERPOLATED, MISSING, OBSERVED, acting_side, build_timeline, build_windows, split_of


def test_timeline_fills_only_inside_a_segment_and_says_so():
    seen = pl.DataFrame({
        "row": [0, 4, 8, 20], "slot": [0] * 4, "segment": [0, 0, 1, 2],
        "u": [0.0, 0.4, 0.5, 0.5], "v": [0.0] * 4, "alive": [True, True, False, True],
    })  # fmt: skip
    segments = np.empty((30, 10), dtype=int)
    t = build_timeline(30, seen, segments=segments)
    assert segments[:9, 0].tolist() == [0] * 5 + [-1] * 3 + [1]
    assert t.state[:9, 0].tolist() == [OBSERVED, *[INTERPOLATED] * 3, OBSERVED, *[MISSING] * 3, OBSERVED]
    assert np.isclose(t.uv[2, 0, 0], 0.2, atol=1e-3)
    assert (t.state[9:20, 0] == MISSING).all() and (t.state[:, 1:] == MISSING).all()
    assert not t.alive[8, 0]


GAMES = pl.DataFrame({"game_id": ["g"], "duration_s": [62]})
EVENTS = pl.DataFrame({
    "game_id": ["g"] * 4, "clock_s": [10, 41, 41, 55], "kind": ["kill", "tower", "kill", "plate"],
    "side": ["blue", "red", "red", "blue"],
})  # fmt: skip


def test_windows_overlap_and_end_on_events():
    w = build_windows(GAMES, EVENTS)
    regular = w.filter(pl.col("ended_by").is_null())
    assert regular["start_s"].to_list() == [0, 5, 10, 15, 20, 25, 30]
    assert (w["end_s"] - w["start_s"]).unique().to_list() == [30]
    ending = w.filter(pl.col("ended_by").is_not_null())
    assert ending.select("start_s", "ended_by", "acting").rows() == [(11, "tower", "red")]  # 0:10 is too early


def test_acting_side_needs_exactly_one_scoring_team():
    w = build_windows(GAMES, EVENTS).filter(pl.col("ended_by").is_null())
    acting = dict(w.select("start_s", "acting").iter_rows())
    assert acting[0] == "blue" and acting[15] == "red" and acting[30] is None
    assert acting_side(pl.DataFrame({"side": ["blue", "red"]})) is None


def test_every_date_has_one_split_and_the_newest_is_test():
    days = ["2025-01-15T00:00:00Z", "2025-12-31T23:59:00Z", "2026-01-17T00:00:00Z", "2026-03-28T00:00:00Z", "2026-10-12T00:00:00Z"]
    assert [split_of(d) for d in days] == ["train", "train", "validation", "test", "test"]
