"""Evidence from the last phase of overlapping windows, on a made-up game."""

import numpy as np
import polars as pl
import pytest

from ghostline import config, gamestate
from ghostline.geometry import from_uv
from ghostline.tactic_facts import COMPONENTS, KEY, load
from ghostline.windows import INTERPOLATED, MISSING, OBSERVED, Timeline


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "artifacts", lambda name: tmp_path / name)
    data, root = tmp_path / "windows", tmp_path / "behaviour"
    data.mkdir()
    root.mkdir()
    catalog = pl.DataFrame({
        "window": [1, 2], "game_id": ["g"] * 2, "split": ["train"] * 2,
        "start_s": [0, 5], "end_s": [30, 35], "row": [2, 7],
    })
    catalog.write_parquet(data / "windows.parquet")
    catalog[[0, 0, 1]].with_columns(
        pl.Series("side", [0, 1, 0]),
        pl.Series("visits", np.array([[-1, 2, 2], [3, 3, 3], [2, 2, -1]])),
        pl.Series("alive_count", np.array([[5, 5, 5], [5, 5, 4], [5, 5, 5]])),
    ).write_parquet(root / "windows.parquet")
    states = gamestate.Situations.empty(38)
    states.alive[22] = [5, 4]
    states.save(data)
    uv = np.full((38, 10, 2), config.load()["approaches"]["pit"])
    timeline = Timeline(uv, np.full((38, 10), OBSERVED), np.ones((38, 10), bool))
    timeline.state[22, 5] = INTERPOLATED
    timeline.state[22, 6] = MISSING
    timeline.alive[22, 7] = False
    timeline.uv[22, 8] = [0, 0]
    timeline.save(data)
    distance = np.zeros((3, 3, 5))
    distance[1, -1, 1:3] = np.nan
    distance[1, -1, 3] = np.linalg.norm(uv[22, 0]) * (from_uv(1, 0)[0] - from_uv(0, 0)[0])
    np.savez(root / "measurements.npz", start_distance=distance, pit=np.arange(45).reshape(3, 3, 5))
    return root


def test_sides_phase_and_opponent_evidence(files):
    index, values = load(None)
    assert index.select("side", "phase_s", "approach", "alive_count", "enemy_alive", "enemy_near", "enemy_seen").rows() == [
        (0, 20, 2, 5, 4, 2, 3), (1, 20, 3, 4, 5, 5, 5),
    ]
    assert values["pit"].tolist() == [[10, 11, 12, 13, 14], [25, 26, 27, 28, 29]]
    assert index["model_source"].to_list() == ["absent"] * 2
    assert index["model_pit"].to_list() == [-1, -1]


def test_prediction_priority_alignment_and_stale_data(files):
    index, _ = load(None)
    for name, source in [("geometry", "geometry_multitask"), ("comparison", "combined_multitask")]:
        path = files / name / "sequence.parquet"
        path.parent.mkdir()
        rows = index.select(KEY).with_columns(*[pl.Series(f"{source}_{k}", [1, 2]) for k in COMPONENTS])
        rows.reverse().write_parquet(path)
        joined, _ = load(None)
        assert joined["model_source"].to_list() == [source] * 2
        assert joined["model_pit"].to_list() == [1, 2]
    rows.with_columns(phase_s=pl.lit(25, dtype=pl.Int64)).write_parquet(path)
    with pytest.raises(ValueError, match="behaviour-trial"):
        load(None)


def test_stale_player_and_window_data(files):
    catalog = pl.read_parquet(files / "windows.parquet")
    catalog[[1, 0, 2]].write_parquet(files / "windows.parquet")
    with pytest.raises(ValueError, match="Player tracks"):
        load(None)
    catalog.with_columns(row=pl.col("row") + 1).write_parquet(files / "windows.parquet")
    with pytest.raises(ValueError, match="search windows"):
        load(None)


def test_missing_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "artifacts", lambda name: tmp_path / name)
    with pytest.raises(SystemExit, match="ghostline behaviour"):
        load("demo")
