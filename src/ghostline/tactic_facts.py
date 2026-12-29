"""What the tactic tree reads: each team's phases at an objective, and where every player is.

A phase is 10 s of a team's visit to the pit, cut every 5 s. It starts while the objective is up
or about to spawn, so the phase in which someone takes it counts and later ones don't.
"""

from pathlib import Path

import numpy as np
import polars as pl

from ghostline import approaches, config, gamestate
from ghostline.behaviour_data import measure_phases
from ghostline.geometry import ZONES, from_uv, lane_zones
from ghostline.windows import MISSING, Timeline, build_timeline, folder, position_rows

COMPONENTS = ("pit", "enemy", "cohesion")
PLACES = {"dragon": "pit", "baron": "baron_pit"}  # each objective and its pit in [approaches]
AREAS = ("dragon", "baron", "top", "mid", "bot", "jungle", "blue_base", "red_base")
UNSEEN, DEAD = -1, -2


def areas(timeline: Timeline) -> np.ndarray:
    """[rows, 10] the one area each player is in, as a place in AREAS, or UNSEEN or DEAD.

    Near a pit counts as that objective, even in the river. Jungle is everything outside
    the lanes, bases and pits.
    """
    c = config.load()["approaches"]
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    out = np.empty(timeline.state.shape, np.int8)
    zone_area = np.array([AREAS.index("blue_base" if z == "base" else z) for z in ZONES], np.int8)
    for first in range(0, len(out), 200_000):
        rows = slice(first, first + 200_000)
        uv = timeline.uv[rows].astype(np.float32)
        x, y = from_uv(uv[..., 0], uv[..., 1])
        zone = lane_zones(x, y)
        part = zone_area[zone]
        part[(zone == ZONES.index("base")) & (x + y > config.load()["map"]["mirror_sum"])] = AREAS.index("red_base")
        for name, key in PLACES.items():
            part[np.hypot(uv[..., 0] - c[key][0], uv[..., 1] - c[key][1]) * scale <= c["near_units"]] = AREAS.index(name)
        part[timeline.state[rows] == MISSING] = UNSEEN
        part[~timeline.alive[rows]] = DEAD
        out[rows] = part
    return out


def relevant(state: gamestate.Situations, place: str) -> np.ndarray:
    """True at every second the objective is up or spawns within soon_s."""
    i, soon = gamestate.MONSTERS.index(place), config.load()["approaches"]["soon_s"]
    status, timer = state.status[:, i], state.timer[:, i]
    return (status == gamestate.ALIVE) | ((status == gamestate.UPCOMING) & (timer >= 0) & (timer <= soon))


def phases(games: pl.DataFrame, timeline: Timeline, state: gamestate.Situations, place: str) -> pl.DataFrame:
    """Every phase of every visit by three or more of one team."""
    c = config.load()
    width, stride = c["behaviour"]["phase_s"], c["windows"]["stride_s"]
    soon, out, visit = relevant(state, place), [], 0
    for g in games.iter_rows(named=True):
        offset, last_start = g["offset"], g["duration_s"] - width
        rows = slice(offset, offset + g["duration_s"] + 1)
        game = Timeline(timeline.uv[rows], timeline.state[rows], timeline.alive[rows])
        for side, first, last in approaches.find(game, soon[rows], tuple(c["approaches"][PLACES[place]])):
            starts = range(-(-first // stride) * stride, min(last, last_start) + 1, stride)
            out += [(g["game_id"], g["split"], side, visit, s, offset + s) for s in starts if soon[offset + s]]
            visit += 1
    schema = {"game_id": pl.String, "split": pl.String, "side": pl.Int32, "approach": pl.Int32, "phase_s": pl.Int64, "row": pl.Int64}
    found = pl.DataFrame(out, schema=schema, orient="row")
    return found.with_columns(end_s=pl.col("phase_s") + width, place=pl.lit(place))


def _opponents(index: pl.DataFrame, timeline: Timeline, state: gamestate.Situations, place: str) -> dict[str, np.ndarray]:
    """Who else is there when the phase starts, and whether the objective is up."""
    c, side, rows = config.load(), index["side"].to_numpy(), index["row"].to_numpy()
    at = rows[:, None], np.arange(5) + 5 * (1 - side[:, None])
    seen = (timeline.state[at] != MISSING) & timeline.alive[at]
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    away = np.linalg.norm((timeline.uv[at] - c["approaches"][PLACES[place]]) * scale, axis=-1)
    i, side_took = gamestate.MONSTERS.index(place), state.taken[:, gamestate.TAKEN.index(place)]
    took = side_took[rows + c["behaviour"]["phase_s"], side] > side_took[rows, side]
    return {
        "alive_count": state.alive[rows, side], "enemy_alive": state.alive[rows, 1 - side],
        "enemy_near": (seen & (away <= c["tactics"]["contest_units"])).sum(1), "enemy_seen": seen.sum(1),
        "up": state.status[rows, i] == gamestate.ALIVE, "took": took,
    }


def _fighting(index: pl.DataFrame, events: pl.DataFrame, timeline: Timeline, place: str) -> dict[str, np.ndarray]:
    """Deaths near the pit up to the end of each phase, and ultimates our team used there during it.

    events needs row, kind, slot (the player who died or used it), u and v. Every kill has a position.
    """
    c, side, rows = config.load(), index["side"].to_numpy(), index["row"].to_numpy()
    width, before = c["behaviour"]["phase_s"], c["tactics"]["death_before_s"]
    pit, scale = c["approaches"][PLACES[place]], from_uv(1, 0)[0] - from_uv(0, 0)[0]

    def count(at, team, first, until=width):
        """Events of our team (or theirs) after first, and up to this many seconds into the phase."""
        out = np.zeros(len(index), np.int16)
        for ours in (0, 1):
            mine, times = side == ours, np.sort(at[team == ours])
            out[mine] = np.searchsorted(times, rows[mine] + until, "right") - np.searchsorted(times, first[mine], "right")
        return out

    kills = events.filter(pl.col("kind") == "kill")
    u, v = kills["u"].to_numpy(), kills["v"].to_numpy()
    near = np.hypot(u - pit[0], v - pit[1]) * scale <= c["behaviour"]["radius"]
    at, team = kills["row"].to_numpy()[near], kills["slot"].to_numpy()[near] // 5
    # A game's first rows can't reach back into the one before.
    since = np.maximum(rows - before, rows - index["phase_s"].to_numpy()) - 1
    out = {"own_deaths": count(at, team, since), "enemy_deaths": count(at, 1 - team, since),
           "early_deaths": count(at, team, since, c["tactics"]["death_until_s"])}

    casts = events.filter(pl.col("kind") == "ultimate")
    at, slot = casts["row"].to_numpy(), casts["slot"].to_numpy()
    known = timeline.state[at, slot] != MISSING
    away = np.linalg.norm((timeline.uv[at, slot] - pit) * scale, axis=-1)
    there = known & (away <= c["behaviour"]["radius"])
    return out | {
        "ultimates": count(at[there], slot[there] // 5, rows),
        "ultimates_unplaced": count(at[~known], slot[~known] // 5, rows),
    }


def _predictions(root: Path, index: pl.DataFrame) -> pl.DataFrame:
    """The multi-task model's states, where it has read the same dragon phase. Never a predicted tactic."""
    key = ["game_id", "side", "phase_s"]
    for run, source in (("comparison", "combined_multitask"), ("geometry", "geometry_multitask")):
        path = root / run / "sequence.parquet"
        if not path.exists():
            continue
        fields = {f"{source}_{k}": f"model_{k}" for k in COMPONENTS}
        saved = pl.read_parquet(path, columns=[*key, *fields]).rename(fields).with_columns(place=pl.lit("dragon"))
        if saved.n_unique(key) != len(saved):
            raise ValueError(f"Duplicate phases in {path}. Run ghostline behaviour-trial again.")
        joined = index.join(saved, on=[*key, "place"], how="left", maintain_order="left")
        if joined["model_pit"].null_count() == len(joined):
            raise ValueError(f"No phase in {path} matches these games. Run ghostline behaviour-trial again.")
        return joined.with_columns(pl.col(*fields.values()).fill_null(-1), model_source=pl.lit(source))
    return index.with_columns(
        *[pl.lit(-1, dtype=pl.Int8).alias(f"model_{k}") for k in COMPONENTS],
        model_source=pl.lit("absent"),
    )


def _events(clean: Path, games: pl.DataFrame) -> pl.DataFrame:
    """Kills and ultimates as (row, kind, slot of the victim or caster, u, v)."""
    from ghostline.roles import ROLES

    slot = pl.col("role").replace_strict({r: i for i, r in enumerate(ROLES)}, return_dtype=pl.Int64)
    people = pl.scan_parquet(clean / "participants.parquet").select(
        "game_id", player=pl.col("player_id"), slot=slot + 5 * (pl.col("side") == "red")
    )
    who = pl.when(pl.col("kind") == "kill").then("target_id").otherwise("actor_id")
    return (
        pl.scan_parquet(clean / "events.parquet").filter(pl.col("kind").is_in(["kill", "ultimate"]))
        .with_columns(player=who)
        .join(games.lazy().select("game_id", "offset", "duration_s"), on="game_id")
        .join(people, on=["game_id", "player"])
        .filter(pl.col("clock_s").is_between(0, pl.col("duration_s")))
        .select("kind", "slot", "u", "v", row=pl.col("offset") + pl.col("clock_s"))
        .collect()
    )


def load(n: int | str | None) -> tuple[pl.DataFrame, dict[str, np.ndarray]]:
    """Every phase at every objective once, for train and validation games, with per-player values."""
    clean, data = folder(n, "clean"), folder(n, "windows")
    if not (data / "situations.npz").exists() or not (clean / "events.parquet").exists():
        raise SystemExit("Run ghostline clean and ghostline windows first with the same series selection.")
    settings = config.load()["behaviour"]
    games = pl.read_parquet(data / "games.parquet").filter(pl.col("split").is_in(["train", "validation"]))
    state = gamestate.Situations.load(data)
    segments = np.empty((len(state.status), 10), np.int32)
    timeline = build_timeline(len(segments), position_rows(clean, games), segments=segments)
    events = _events(clean, games)
    tables, values = [], []
    for place, key in PLACES.items():
        index = phases(games, timeline, state, place)
        if index.is_empty():
            continue
        facts = _opponents(index, timeline, state, place) | _fighting(index, events, timeline, place)
        tables.append(index.with_columns(**facts))
        pit = tuple(config.load()["approaches"][key])
        values.append(measure_phases(index["row"].to_numpy(), index["side"].to_numpy(), timeline, segments, pit, settings))
    if not tables:
        raise SystemExit("No team visited the dragon or Baron pit in these games")
    index = _predictions(folder(n, "behaviour"), pl.concat(tables))
    return index, {k: np.concatenate([v[k] for v in values]) for k in values[0]}
