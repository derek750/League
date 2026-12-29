"""Phase 3, step 1: a per-second timeline for every game, and windows over it."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl

from ghostline import config, gamestate
from ghostline.roles import ROLES

MISSING, OBSERVED, INTERPOLATED = 0, 1, 2
EPIC = ("dragon", "baron", "herald", "grub", "atakhan")
ENDINGS = ("kill", "tower", *EPIC)  # events that get a window ending on them
SCORING = (*ENDINGS, "plate", "inhibitor")  # events that show which team is acting


def folder(n: int | str | None, step: str) -> Path:
    return config.artifacts(step if n is None else f"{step}_{n}")


def split_of(scheduled_start: str) -> str:
    s = config.load()["splits"]
    day = scheduled_start[:10]
    return "test" if day >= s["test_from"] else "validation" if day >= s["validation_from"] else "train"


@dataclass
class Timeline:
    """Every game laid end to end, one row per game second.

    Slots 0-4 are blue and 5-9 are red, each in role order.
    """

    uv: np.ndarray  # [rows, 10, 2], meaningless where state is MISSING
    state: np.ndarray  # [rows, 10] MISSING, OBSERVED or INTERPOLATED
    alive: np.ndarray  # [rows, 10]

    def save(self, out: Path) -> None:
        for name in ("uv", "state", "alive"):
            np.save(out / f"{name}.npy", getattr(self, name))

    @classmethod
    def load(cls, out: Path) -> "Timeline":
        return cls(*(np.load(out / f"{name}.npy") for name in ("uv", "state", "alive")))


def build_timeline(rows: int, positions: pl.DataFrame, *, segments: np.ndarray | None = None) -> Timeline:
    """positions needs row, slot, u, v, alive and segment, sorted by slot then row."""
    uv = np.zeros((rows, 10, 2), np.float16)
    state = np.zeros((rows, 10), np.uint8)
    alive = np.ones((rows, 10), bool)
    row, slot, segment = (positions[c].to_numpy() for c in ("row", "slot", "segment"))
    at, living = positions.select("u", "v").to_numpy(), positions["alive"].to_numpy()

    # Fill between neighbours in the same segment, which are never more than max_gap_s apart.
    gap = np.diff(row)
    linked = (np.diff(slot) == 0) & (np.diff(segment) == 0) & (gap > 1) & (gap <= config.load()["clean"]["max_gap_s"])
    if segments is not None:
        segments.fill(-1)
        segments[row, slot] = segment
    for step in range(1, config.load()["clean"]["max_gap_s"]):
        i = np.flatnonzero(linked & (gap > step))
        share = (step / gap[i])[:, None]
        uv[row[i] + step, slot[i]] = at[i] + share * (at[i + 1] - at[i])
        state[row[i] + step, slot[i]] = INTERPOLATED
        alive[row[i] + step, slot[i]] = living[i]
        if segments is not None:
            segments[row[i] + step, slot[i]] = segment[i]
    uv[row, slot], state[row, slot], alive[row, slot] = at, OBSERVED, living
    return Timeline(uv, state, alive)


def acting_side(events: pl.DataFrame) -> str | None:
    """The only team that scored anything, or None if neither or both did."""
    sides = events["side"].drop_nulls().unique().to_list()
    return sides[0] if len(sides) == 1 else None


def build_windows(games: pl.DataFrame, events: pl.DataFrame) -> pl.DataFrame:
    """Overlapping windows, plus one ending at each kill, tower and epic monster."""
    w = config.load()["windows"]
    regular = (
        games.filter(pl.col("duration_s") >= w["length_s"])
        .select("game_id", start_s=pl.int_ranges(0, pl.col("duration_s") - w["length_s"] + 1, w["stride_s"]))
        .explode("start_s")
        .with_columns(ended_by=pl.lit(None, pl.String), ended_side=pl.lit(None, pl.String))
    )
    # Several things can happen in one second. The rarest names the window.
    rank = {k: i for i, k in enumerate(("baron", "atakhan", "herald", "dragon", "grub", "tower", "kill"))}
    ending = (
        events.filter(pl.col("kind").is_in(ENDINGS), pl.col("clock_s") >= w["length_s"])
        .sort("game_id", "clock_s", pl.col("kind").replace_strict(rank))
        .unique(["game_id", "clock_s"], keep="first", maintain_order=True)
        .select("game_id", start_s=pl.col("clock_s") - w["length_s"], ended_by="kind", ended_side="side")
    )
    windows = pl.concat([regular, ending], how="vertical_relaxed").with_columns(end_s=pl.col("start_s") + w["length_s"])

    scoring = events.filter(pl.col("kind").is_in(SCORING)).select("game_id", "clock_s", "kind", "side").sort("clock_s")
    windows = windows.with_row_index("window")
    inside = windows.join(scoring, on="game_id").filter(
        pl.col("clock_s") > pl.col("start_s"), pl.col("clock_s") <= pl.col("end_s")
    )
    summary = inside.group_by("window").agg(
        sides=pl.col("side").drop_nulls().unique(), contains=pl.col("kind").unique().sort()
    )
    only_side = pl.when(pl.col("sides").list.len() == 1).then(pl.col("sides").list.first())
    return (
        windows.join(summary, on="window", how="left", maintain_order="left")
        .with_columns(acting=pl.coalesce("ended_side", only_side), contains=pl.col("contains").fill_null([]))
        .drop("sides", "ended_side")
    )


def position_rows(clean: Path, games: pl.DataFrame) -> pl.DataFrame:
    """Load only the selected games, ordered for build_timeline."""
    slot = pl.col("role").replace_strict({r: i for i, r in enumerate(ROLES)}, return_dtype=pl.Int64)
    players = pl.scan_parquet(clean / "participants.parquet").with_columns(slot=slot + 5 * (pl.col("side") == "red"))
    return (
        pl.scan_parquet(clean / "positions.parquet")
        .join(games.lazy().select("game_id", "offset"), on="game_id")
        .join(players.select("game_id", "player_id", "slot"), on=["game_id", "player_id"])
        .select("slot", "u", "v", "alive", "segment", row=pl.col("offset") + pl.col("clock_s"))
        .sort("slot", "row")
        .collect()
    )


def run(n: int | str | None) -> None:
    clean, out = folder(n, "clean"), folder(n, "windows")
    read = lambda t: pl.read_parquet(clean / f"{t}.parquet")
    w = config.load()["windows"]

    games = read("games").sort("scheduled_start", "series_id", "session", "game_number")
    lengths = games["duration_s"] + 1 + w["pad_s"]
    games = games.with_columns(
        offset=lengths.cum_sum() - lengths,
        split=pl.col("scheduled_start").map_elements(split_of, return_dtype=pl.String),
    )
    positions = position_rows(clean, games)
    timeline = build_timeline(int(lengths.sum()), positions)
    timeline.save(out)

    whole = games.to_dicts()
    who = read("participants").select("game_id", "team_id", "side", "player_id").iter_rows()
    history = gamestate.load_events(clean, games["game_id"].to_list())
    gamestate.build(int(lengths.sum()), whole, history, gamestate.game_sides(whole, who)).save(out)

    sides = pl.concat([
        games.select("game_id", team_id="blue_team_id", side=pl.lit("blue")),
        games.select("game_id", team_id="red_team_id", side=pl.lit("red")),
    ])  # fmt: skip
    events = read("events").filter(pl.col("kind").is_in(SCORING)).join(sides, on=["game_id", "team_id"], how="left")
    windows = build_windows(games, events).join(
        games.select("game_id", "series_id", "split", "league", "offset"), on="game_id", how="left", maintain_order="left"
    )
    start = (windows["offset"] + windows["start_s"]).to_numpy()
    known = np.concatenate([[0], np.cumsum((timeline.state != MISSING).sum(1))])
    seen = np.concatenate([[0], np.cumsum((timeline.state == OBSERVED).any(1))])
    stop = start + w["length_s"] + 1  # both end seconds count
    windows = windows.with_columns(
        row=pl.Series(start),
        coverage=pl.Series((known[stop] - known[start]) / (10 * (w["length_s"] + 1))),
        snapshots=pl.Series(seen[stop] - seen[start]),
    ).drop("offset")
    games.write_parquet(out / "games.parquet")
    windows.write_parquet(out / "windows.parquet")

    summary = {
        "games": games.height, "windows": windows.height, "timeline_rows": len(timeline.state),
        "by_split": dict(sorted(windows["split"].value_counts().iter_rows())),
        "series_by_split": dict(sorted(games.group_by("split").agg(pl.col("series_id").n_unique()).iter_rows())),
        "ended_by": dict(sorted(windows["ended_by"].drop_nulls().value_counts().iter_rows())),
        "acting_side_clear": round(windows["acting"].is_not_null().mean(), 3),
        "coverage_p10_p50_p90": [round(windows["coverage"].quantile(q), 2) for q in (0.1, 0.5, 0.9)],
        "snapshots_p10_p50_p90": [windows["snapshots"].quantile(q) for q in (0.1, 0.5, 0.9)],
    }  # fmt: skip
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary))
