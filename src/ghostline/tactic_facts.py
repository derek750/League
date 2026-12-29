"""Join per-player tracks, opponents at phase start and optional component predictions."""

from pathlib import Path

import numpy as np
import polars as pl

from ghostline import config
from ghostline.geometry import from_uv
from ghostline.windows import MISSING, Timeline, folder

COMPONENTS = ("pit", "enemy", "cohesion")
KEY = ["window", "game_id", "side", "split", "end_s", "approach", "phase_s"]


def _predictions(root: Path, index: pl.DataFrame) -> pl.DataFrame:
    """Class IDs use behaviour_data.NAMES. Never import a predicted tactic as evidence."""
    for run, source in (("comparison", "combined_multitask"), ("geometry", "geometry_multitask")):
        path = root / run / "sequence.parquet"
        if not path.exists():
            continue
        fields = {f"{source}_{k}": f"model_{k}" for k in COMPONENTS}
        saved = pl.read_parquet(path, columns=[*KEY, *fields]).rename(fields)
        if len(saved) != len(index) or saved.n_unique(KEY) != len(saved):
            raise ValueError(f"Stale or duplicate phases in {path}. Run ghostline behaviour-trial again.")
        joined = index.join(saved, on=KEY, how="left", maintain_order="left")
        if any(joined[k].null_count() for k in fields.values()):
            raise ValueError(f"Misaligned phases in {path}. Run ghostline behaviour-trial again.")
        return joined.with_columns(model_source=pl.lit(source))
    return index.with_columns(
        *[pl.lit(-1, dtype=pl.Int8).alias(f"model_{k}") for k in COMPONENTS],
        model_source=pl.lit("absent"),
    )


def load(n: int | str | None) -> tuple[pl.DataFrame, dict[str, np.ndarray]]:
    """Each active phase exactly once, from the search window that ends with it."""
    root, data = folder(n, "behaviour"), folder(n, "windows")
    if not all((root / name).exists() for name in ("windows.parquet", "measurements.npz")):
        raise SystemExit("Run ghostline behaviour first with the same series selection.")
    c = config.load()
    phase = c["behaviour"]["phase_s"]
    windows = pl.read_parquet(root / "windows.parquet")
    active = windows["visits"].to_numpy()[:, -1] >= 0
    selected = windows.filter(active)
    with np.load(root / "measurements.npz") as saved:
        values = {}
        for k, v in saved.items():
            if v.shape != (len(windows), 3, 5):
                raise ValueError("Measurements do not match behaviour windows. Run ghostline behaviour again.")
            values[k] = v[active, -1]

    # Reject stale identities before indexing by timeline row. Both sides may share a window.
    keys = ["window", "game_id", "split", "start_s", "end_s", "row"]
    catalog = pl.read_parquet(data / "windows.parquet", columns=keys)
    if (selected.join(catalog, on=keys, how="anti").height
            or not selected["split"].is_in(["train", "validation"]).all()
            or not selected["side"].is_in([0, 1]).all()
            or (selected["end_s"] - selected["start_s"] != 3 * phase).any()
            or selected.n_unique(["game_id", "side", "end_s"]) != len(selected)):
        raise ValueError("Behaviour rows do not match search windows. Run ghostline behaviour again.")

    team = selected["side"].to_numpy()
    rows = selected["row"].to_numpy() + 2 * phase
    with np.load(data / "situations.npz") as states:
        alive = states["alive"][rows]
    ours = alive[np.arange(len(rows)), team]
    if not np.array_equal(ours, selected["alive_count"].to_numpy()[:, -1]):
        raise ValueError("Alive counts do not match game states. Run ghostline behaviour again.")

    timeline = Timeline.load(data)
    slots = (np.arange(10) + 5 * team[:, None]) % 10
    at = rows[:, None], slots
    seen = (timeline.state[at] != MISSING) & timeline.alive[at]
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    distance = np.linalg.norm((timeline.uv[at] - c["approaches"]["pit"]) * scale, axis=-1)
    # The positional NPZ has no IDs. Check alignment against our own starting distances.
    expected = np.where(seen[:, :5], distance[:, :5], np.nan)
    if not np.allclose(expected, values["start_distance"], equal_nan=True):
        raise ValueError("Player tracks do not match behaviour rows. Run ghostline behaviour again.")
    near = seen[:, 5:] & (distance[:, 5:] <= c["tactics"]["contest_units"])
    index = selected.select(
        "window", "game_id", "split", "side", "end_s",
        phase_s=pl.col("end_s") - phase,
        approach=pl.col("visits").arr.last(),
        alive_count=pl.Series(ours),
        enemy_alive=pl.Series(alive[np.arange(len(rows)), 1 - team]),
        enemy_near=pl.Series(near.sum(1)),
        enemy_seen=pl.Series(seen[:, 5:].sum(1)),
    )
    return _predictions(root, index), values
