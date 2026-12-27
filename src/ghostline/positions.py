"""Position tracks: where they may be joined up, and careful interpolation."""

import math
from bisect import bisect_left

from ghostline import config


def split_segments(track: list[tuple[int, float, float, int]]) -> list[int]:
    """Number the stretches of one player's track that are safe to interpolate within.

    track is [(clock, x, y, life)] in clock order, where life goes up at each death and
    respawn. A new segment starts after a death, a respawn, a jump too fast to be walking
    (recall, teleport and similar, which the feed doesn't record) or a long gap.
    """
    s = config.load()["clean"]
    segments, current = [], 0
    for i, (clock, x, y, life) in enumerate(track):
        if i:
            c0, x0, y0, life0 = track[i - 1]
            gap = clock - c0
            jumped = math.dist((x, y), (x0, y0)) > s["jump_speed"] * gap + s["jump_slack"]
            if gap > s["max_gap_s"] or life != life0 or jumped:
                current += 1
        segments.append(current)
    return segments


def position_at(
    clocks: list[int], points: list[tuple[float, float]], segments: list[int], clock: float
) -> tuple[float, float, bool] | None:
    """Position at a moment as (x, y, interpolated), or None if it isn't known."""
    i = bisect_left(clocks, clock)
    if i < len(clocks) and clocks[i] == clock:
        return (*points[i], False)
    if i == 0 or i == len(clocks) or segments[i - 1] != segments[i]:
        return None
    share = (clock - clocks[i - 1]) / (clocks[i] - clocks[i - 1])
    (x0, y0), (x1, y1) = points[i - 1], points[i]
    return x0 + share * (x1 - x0), y0 + share * (y1 - y0), True


def quality(positions, player_seconds: int) -> dict:
    """How well the tracks can be filled in.

    Hides each living player's real position, predicts it from its two neighbours in the
    same segment, and measures the miss in map units. Neighbours up to max_gap_s apart
    match what interpolation is allowed to do.
    """
    import polars as pl

    who = ["game_id", "player_id"]
    near = lambda c, n: pl.col(c).shift(n).over(who, order_by="clock_s")
    t = positions.with_columns(
        *[near(c, 1).alias(f"{c}_a") for c in ("clock_s", "x", "y", "segment")],
        *[near(c, -1).alias(f"{c}_b") for c in ("clock_s", "x", "y", "segment")],
    ).collect()
    linked = t.filter(pl.col("segment") == pl.col("segment_a"))
    known = linked.select((pl.col("clock_s") - pl.col("clock_s_a")).sum()).item() / player_seconds
    span = pl.col("clock_s_b") - pl.col("clock_s_a")
    share = (pl.col("clock_s") - pl.col("clock_s_a")) / span
    miss = lambda c: pl.col(f"{c}_a") + share * (pl.col(f"{c}_b") - pl.col(f"{c}_a")) - pl.col(c)
    hidden = linked.filter(
        pl.col("alive"), pl.col("segment_b") == pl.col("segment"), span <= config.load()["clean"]["max_gap_s"]
    ).select(gap=span, miss=(miss("x") ** 2 + miss("y") ** 2).sqrt())
    table = hidden.group_by("gap").agg(p50=pl.col("miss").median(), p90=pl.col("miss").quantile(0.9), n=pl.len()).sort("gap")
    return {
        "share_of_player_time_known_or_interpolable": round(known, 3),
        "interpolation_miss_units": {str(r["gap"]): [round(r["p50"]), round(r["p90"]), r["n"]] for r in table.iter_rows(named=True)},
    }  # fmt: skip
