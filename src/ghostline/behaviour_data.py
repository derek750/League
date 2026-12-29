"""Build ordered dragon intervals and weak movement labels, without reading outcomes as features."""

import json

import numpy as np
import polars as pl

from ghostline import approaches, config, gamestate
from ghostline.behaviour import measure
from ghostline.windows import Timeline, build_timeline, folder, position_rows

NAMES = {
    "pit": ("leaving", "steady", "approaching"),
    "enemy": ("withdrawing", "steady", "closing"),
    "cohesion": ("spreading", "steady", "grouping"),
    "tactic": ("hold", "turn", "back_off", "split"),
}


def labels(values: dict[str, np.ndarray], settings: dict) -> dict[str, np.ndarray]:
    """Weak votes from [interval, player] values. -1 means no confident majority."""
    minimum, motion = settings["min_tracks"], settings["motion_units"]
    involved = values["involved"].sum(1)
    majority = involved // 2 + 1
    targets = {}
    for key in ("pit", "enemy", "cohesion"):
        x = values[key]
        enough = np.isfinite(x).sum(1) >= minimum
        vote = np.full(len(x), -1, dtype=int)
        for i, mask in enumerate((x < -motion, abs(x) <= motion, x > motion)):
            vote[enough & (mask.sum(1) >= majority)] = i
        targets[key] = vote

    # Only a participant who started near the pit can hold it or leave it.
    near = config.load()["approaches"]["near_units"]
    start = (values["start_distance"] <= near) & np.isfinite(values["pit"])
    stayed = start & (values["end_distance"] <= near)
    left = start & (values["end_distance"] > settings["leave_units"]) & (values["pit"] < -motion)
    enough = start.sum(1) >= minimum
    tactic = np.full(len(start), -1, dtype=int)
    tactic[enough & (stayed.sum(1) >= majority)] = 0
    tactic[enough & ((left & (values["enemy"] > motion)).sum(1) >= majority)] = 1
    tactic[enough & ((left & (values["enemy"] < -motion)).sum(1) >= majority)] = 2
    tactic[enough & (stayed.sum(1) >= 2) & (left.sum(1) >= 2)] = 3
    targets["tactic"] = tactic
    return targets


def select_windows(games, windows, timeline, state, settings):
    """One example per existing regular window and side. No post-take movements."""
    c = config.load()["approaches"]
    width, phase = config.load()["windows"]["length_s"], settings["phase_s"]
    if width != 3 * phase:
        raise ValueError("Expected three behaviour phases per search window")
    # Mark the existing rows, including distinct returns to the pit.
    visits = np.full((len(state.status), 2), -1, dtype=np.int32)
    status, timer = state.status[:, 0], state.timer[:, 0]
    soon = (status == gamestate.ALIVE) | (
        (status == gamestate.UPCOMING) & (timer >= 0) & (timer <= c["soon_s"])
    )
    count = 0
    for g in games.iter_rows(named=True):
        offset = g["offset"]
        rows = slice(offset, offset + g["duration_s"] + 1)
        game = Timeline(timeline.uv[rows], timeline.state[rows], timeline.alive[rows])
        for side, first, last in approaches.find(game, soon[rows], tuple(c["pit"])):
            visits[offset + first:offset + last + 1, side] = count
            count += 1

    regular = windows.filter(pl.col("ended_by").is_null() & pl.col("split").is_in(["train", "validation"]))
    if (regular["end_s"] - regular["start_s"] != width).any():
        raise ValueError("Window length changed. Rebuild windows before measuring behaviour")
    starts = regular["row"].to_numpy()
    grid = starts[:, None] + np.arange(3) * phase
    parts = []
    for side in (0, 1):
        ids = visits[grid, side]
        # Require dragon still relevant throughout the active part of the window.
        active = (ids >= 0).any(1) & soon[starts + width]
        part = regular.filter(active).select("window", "game_id", "split", "start_s", "end_s", "row")
        parts.append(part.with_columns(
            side=pl.lit(side), visits=pl.Series(ids[active]),
            alive_count=pl.Series(state.alive[grid[active], side]),
        ))
    return count, pl.concat(parts).sort("window", "side")


def measure_phases(rows, sides, timeline, segments, pit, settings):
    """Each phase from its first timeline row, with that side as our team. Values are [phase, player]."""
    results = []
    for row, side in zip(rows.tolist(), sides.tolist()):
        span = slice(row, row + settings["phase_s"] + 1)
        slots = (np.arange(10) + side * 5) % 10
        cut = Timeline(timeline.uv[span, slots], timeline.state[span, slots], timeline.alive[span, slots])
        results.append(measure(cut, pit, settings["radius"], segment=segments[span, slots]))
    return {k: np.stack([v[k] for v in results]) for k in results[0]}


def measurements(index, timeline, segments, settings):
    """Reuse measurements of shared phases across overlapping windows."""
    rows = index["row"].to_numpy()[:, None] + np.arange(3) * settings["phase_s"]
    keys = rows * 2 + index["side"].to_numpy()[:, None]
    unique, inverse = np.unique(keys.ravel(), return_inverse=True)
    values = measure_phases(*np.divmod(unique, 2), timeline, segments, tuple(config.load()["approaches"]["pit"]), settings)
    return {k: v[inverse].reshape(len(index), 3, 5) for k, v in values.items()}


def phase_labels(index, values, settings):
    targets = labels({k: x.reshape(-1, 5) for k, x in values.items()}, settings)
    active = index["visits"].to_numpy() >= 0
    return {k: np.where(active, x.reshape(-1, 3), -1) for k, x in targets.items()}


def stability(before, after, names):
    """Count lost labels separately from switches between concrete labels."""
    result = {}
    for i, name in enumerate(names):
        new = after[before == i]
        result[name] = dict(total=len(new), lost=int((new < 0).sum()), changed=int(((new >= 0) & (new != i)).sum()))
    return result


def run(n):
    settings = config.load()["behaviour"]
    windows, out = folder(n, "windows"), folder(n, "behaviour")
    games = pl.read_parquet(windows / "games.parquet").filter(pl.col("split").is_in(["train", "validation"]))
    state = gamestate.Situations.load(windows)
    positions = position_rows(folder(n, "clean"), games)
    size = len(state.status)
    segments = np.empty((size, 10), dtype=np.int32)
    timeline = build_timeline(size, positions, segments=segments)
    catalog = pl.read_parquet(windows / "windows.parquet", columns=[
        "window", "game_id", "split", "start_s", "end_s", "row", "ended_by"
    ])
    count, index = select_windows(games, catalog, timeline, state, settings)
    if index.is_empty():
        raise SystemExit("No complete dragon intervals in these games")
    values = measurements(index, timeline, segments, settings)
    targets = phase_labels(index, values, settings)
    del timeline, state

    # Drop entire observed seconds before re-interpolating. Keep the original
    # interval boundaries fixed so this tests labels, not approach detection.
    keep = np.random.default_rng(config.load()["seed"]).random(size) >= settings["hide_fraction"]
    hidden = positions.filter(keep[positions["row"].to_numpy()])
    del positions
    masked = build_timeline(size, hidden, segments=segments)
    hidden_values = measurements(index, masked, segments, settings)
    after = phase_labels(index, hidden_values, settings)
    visits = index["visits"].to_numpy()
    report = {
        "approaches": count, "team_windows": len(index), "active_phases": int((visits >= 0).sum()),
        "approaches_with_windows": len(np.unique(visits[visits >= 0])),
        "stability": {k: stability(targets[k], after[k], names) for k, names in NAMES.items()},
        "last_phase": {k: stability(targets[k][:, -1], after[k][:, -1], names) for k, names in NAMES.items()},
    }
    index.write_parquet(out / "windows.parquet")
    np.savez_compressed(out / "measurements.npz", **values)
    np.savez_compressed(out / "hidden_measurements.npz", **hidden_values)
    np.savez_compressed(out / "weak.npz", **targets)
    (out / "measurement.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
