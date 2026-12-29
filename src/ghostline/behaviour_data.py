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


def intervals(games, timeline, state, settings):
    """Start while the team is set up. Allow departures but stop before dragon falls."""
    c = config.load()["approaches"]
    width = settings["interval_s"]
    count, records = 0, []
    for g in games.iter_rows(named=True):
        offset = g["offset"]
        rows = slice(offset, offset + g["duration_s"] + 1)
        game = Timeline(timeline.uv[rows], timeline.state[rows], timeline.alive[rows])
        status, timer = state.status[rows, 0], state.timer[rows, 0]
        soon = (status == gamestate.ALIVE) | (
            (status == gamestate.UPCOMING) & (timer >= 0) & (timer <= c["soon_s"])
        )
        for side, first, last in approaches.find(game, soon, tuple(c["pit"])):
            count += 1
            for start in range(first, last + 1, settings["stride_s"]):
                if start + width >= len(soon) or not soon[start:start + width + 1].all():
                    break
                row = offset + start
                records.append((g["game_id"], g["split"], side, first, start, row, int(state.alive[row, side])))
    cols = ["game_id", "split", "side", "first_s", "start_s", "row", "alive_count"]
    return count, pl.DataFrame(records, schema=cols, orient="row")


def measurements(index, timeline, segments, settings):
    pit = tuple(config.load()["approaches"]["pit"])
    results = []
    for row, side in index.select("row", "side").iter_rows():
        rows = slice(row, row + settings["interval_s"] + 1)
        slots = (np.arange(10) + side * 5) % 10
        cut = Timeline(timeline.uv[rows, slots], timeline.state[rows, slots], timeline.alive[rows, slots])
        results.append(measure(cut, pit, settings["radius"], segment=segments[rows, slots]))
    return {k: np.stack([v[k] for v in results]) for k in results[0]}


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
    count, index = intervals(games, timeline, state, settings)
    if index.is_empty():
        raise SystemExit("No complete dragon intervals in these games")
    values = measurements(index, timeline, segments, settings)
    targets = labels(values, settings)
    del timeline, state

    # Drop entire observed seconds before re-interpolating. Keep the original
    # interval boundaries fixed so this tests labels, not approach detection.
    keep = np.random.default_rng(config.load()["seed"]).random(size) >= settings["hide_fraction"]
    hidden = positions.filter(keep[positions["row"].to_numpy()])
    del positions
    masked = build_timeline(size, hidden, segments=segments)
    after = labels(measurements(index, masked, segments, settings), settings)
    report = {
        "approaches": count, "intervals": len(index),
        "approaches_with_intervals": index.n_unique(["game_id", "side", "first_s"]),
        "stability": {k: stability(targets[k], after[k], names) for k, names in NAMES.items()},
    }
    index.write_parquet(out / "intervals.parquet")
    np.savez_compressed(out / "measurements.npz", **values)
    np.savez_compressed(out / "weak.npz", **targets)
    (out / "measurement.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
