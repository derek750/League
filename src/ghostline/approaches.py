"""Cut out each team's approaches to the dragon pit, describe them in words, and compare labels.

A labeller reads one description and says what the team did (see docs/dragon_labels.md).
The descriptions are derived from the match data, so they only ever go to artifacts/.
"""

import json
import math
import random
from collections import Counter
from pathlib import Path

import numpy as np
import polars as pl

from ghostline import config, gamestate
from ghostline.geometry import from_uv
from ghostline.roles import ROLES
from ghostline.windows import MISSING, Timeline, folder

LABELS = ("stay", "turn", "back_off", "split", "unclear", "other")
COMPASS = ("E", "NE", "N", "NW", "W", "SW", "S", "SE")


def stretches(flags: np.ndarray, min_length: int, merge: int) -> list[tuple[int, int]]:
    """(first, last) of each run of True at least min_length long, joining runs under merge apart."""
    edges = np.flatnonzero(np.diff(np.concatenate([[False], flags, [False]]).astype(np.int8)))
    out: list[tuple[int, int]] = []
    for first, stop in zip(edges[::2], edges[1::2]):
        if stop - first < min_length:
            continue
        if out and first - out[-1][1] - 1 < merge:
            out[-1] = (out[-1][0], int(stop) - 1)
        else:
            out.append((int(first), int(stop) - 1))
    return out


def near_pit(uv: np.ndarray, state: np.ndarray, alive: np.ndarray, pit: tuple[float, float], units: float) -> np.ndarray:
    """[rows, 10] True where a living player with a known position is near the pit."""
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    far = np.hypot(uv[..., 0] - pit[0], uv[..., 1] - pit[1]) * scale
    return (state != MISSING) & alive & (far <= units)


def find(timeline: Timeline, soon: np.ndarray, pit: tuple[float, float]) -> list[tuple[int, int, int]]:
    """One game's approaches as (side, first second, last second). soon is True where dragon matters."""
    c = config.load()["approaches"]
    near = near_pit(timeline.uv, timeline.state, timeline.alive, pit, c["near_units"])
    return [
        (side, first, last)
        for side in (0, 1)
        for first, last in stretches(
            soon & (near[:, side * 5 : side * 5 + 5].sum(1) >= c["players"]), c["min_seconds"], c["merge_s"]
        )
    ]


def cell(uv: np.ndarray, state: int, alive: bool, pit: tuple[float, float]) -> str:
    """A player as distance from the pit in hundreds of units and the direction from it."""
    if not alive:
        return "dead"
    if state == MISSING:
        return "?"
    (x, y), (px, py) = from_uv(float(uv[0]), float(uv[1])), from_uv(*pit)
    angle = math.atan2(y - py, x - px)
    return f"{round(math.dist((x, y), (px, py)) / 100)}{COMPASS[round(angle / (math.pi / 4)) % 8]}"


def what_happened(event: dict, side: int, sides: dict[str, int], roles: dict[str, str]) -> str | None:
    """One line for an event worth telling the labeller, from the labelled team's side."""
    by = gamestate.taker(event, sides)
    if by is None:
        return None
    who = "US" if by == side else "THEM"
    if event["kind"] == "kill":
        return f"{who} killed {'THEM' if by == side else 'US'} {roles.get(event['target_id'], '?')}"
    if event["kind"] == "dragon":
        return f"{who} took {'ELDER ' if 'ElderDragon' in event['type'] else ''}DRAGON"
    if event["kind"] in ("baron", "herald", "tower", "inhibitor"):
        return f"{who} took {event['kind']}"
    return None


def describe(
    timeline: Timeline, now: dict[str, np.ndarray], events: list[dict], sides: dict[str, int],
    roles: dict[str, str], pit: tuple[float, float], side: int, first: int, last: int,
) -> str:  # fmt: skip
    """The approach as a small table, "US" being the labelled team. now holds status, timer, alive."""
    c = config.load()["approaches"]
    start = max(first - c["before_s"], 0)
    end = min(last + c["after_s"], start + c["max_shown_s"], len(timeline.state) - 1)
    lines = [
        f"US = {gamestate.SIDES[side]} side. Three or more of US near the pit from +{first - start}s to +{last - start}s.",
        "time | dragon | US " + " ".join(ROLES) + " | THEM " + " ".join(ROLES),
    ]
    seconds = list(range(start, end + 1, c["step_s"]))
    for i, second in enumerate(seconds):
        status, timer = now["status"][second], now["timer"][second]
        dragon = "up" if status == gamestate.ALIVE else f"in {timer}s" if timer > 0 else "not up"
        teams = [
            " ".join(
                cell(timeline.uv[second, s], timeline.state[second, s], timeline.alive[second, s], pit)
                for s in range(team * 5, team * 5 + 5)
            )
            for team in (side, 1 - side)
        ]
        lines.append(f"+{second - start} | {dragon} | {teams[0]} | {teams[1]}")
        until = seconds[i + 1] if i + 1 < len(seconds) else end + 1
        for e in events:
            if second <= e["clock_s"] < until and (text := what_happened(e, side, sides, roles)):
                lines.append(f"    +{e['clock_s'] - start}s: {text}")
    return "\n".join(lines)


def extract(n: int | None) -> None:
    """Find every approach in the train and validation games and write a sample in batches."""
    c = config.load()["approaches"]
    clean, windows, out = folder(n, "clean"), folder(n, "windows"), folder(n, "labels")
    games = pl.read_parquet(windows / "games.parquet").filter(pl.col("split") != "test").to_dicts()
    ids = [g["game_id"] for g in games]
    people = pl.read_parquet(clean / "participants.parquet")
    sides = gamestate.game_sides(games, people.select("game_id", "team_id", "side", "player_id").iter_rows())
    roles: dict[str, dict[str, str]] = {g: {} for g in ids}
    for game, player, role in people.select("game_id", "player_id", "role").iter_rows():
        if game in roles:
            roles[game][player] = role
    history = gamestate.load_events(clean, ids)
    pit = tuple(c["pit"])
    timeline, situation = Timeline.load(windows), gamestate.Situations.load(windows)

    def one(game: dict) -> tuple[Timeline, dict[str, np.ndarray]]:
        rows = slice(game["offset"], game["offset"] + game["duration_s"] + 1)
        cut = Timeline(timeline.uv[rows], timeline.state[rows], timeline.alive[rows])
        return cut, {"status": situation.status[rows, 0], "timer": situation.timer[rows, 0]}

    found = []
    for game in games:
        cut, now = one(game)
        soon = (now["status"] == gamestate.ALIVE) | (
            (now["status"] == gamestate.UPCOMING) & (now["timer"] >= 0) & (now["timer"] <= c["soon_s"])
        )
        found += [(game, side, first, last) for side, first, last in find(cut, soon, pit)]

    picked = random.Random(config.load()["seed"]).sample(found, min(c["sample"], len(found)))
    (out / "batches").mkdir(parents=True, exist_ok=True)
    key, texts = {}, []
    for i, (game, side, first, last) in enumerate(picked, 1):
        name, gid = f"e{i:03}", game["game_id"]
        cut, now = one(game)
        text = describe(cut, now, history.get(gid, []), sides[gid], roles[gid], pit, side, first, last)
        texts.append(f"## {name}\n{text}\n")
        key[name] = {"game_id": gid, "side": gamestate.SIDES[side], "first_s": first, "last_s": last, "split": game["split"]}
    for b in range(0, len(texts), c["batch"]):
        (out / "batches" / f"batch_{b // c['batch'] + 1}.txt").write_text("\n".join(texts[b : b + c["batch"]]), "utf-8")
    (out / "key.json").write_text(json.dumps(key, indent=1))
    print(f"{len(found)} approaches in {len(games)} games. Wrote {len(picked)} to {out / 'batches'}")


def read_labels(path: Path) -> dict[str, dict]:
    """Every *.jsonl in a folder, as {id: row}. A bad or repeated label is an error, not a guess."""
    out: dict[str, dict] = {}
    for file in sorted(path.glob("*.jsonl")):
        for line in file.read_text("utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row["label"] not in LABELS:
                raise ValueError(f"{file.name}: {row['id']} has unknown label {row['label']!r}")
            if row["id"] in out:
                raise ValueError(f"{file.name}: {row['id']} is labelled twice")
            out[row["id"]] = row
    return out


def agreement(a: list[str], b: list[str]) -> tuple[float, float]:
    """Share of matching labels, and Cohen's kappa: agreement beyond what chance would give."""
    same = sum(x == y for x, y in zip(a, b)) / len(a)
    left, right = Counter(a), Counter(b)
    chance = sum(left[k] * right[k] for k in left) / len(a) ** 2
    return same, 1.0 if chance == 1 else (same - chance) / (1 - chance)


def score(n: int | None) -> None:
    """Compare passes a and b, list the disagreements, and merge in any third opinion."""
    out = folder(n, "labels")
    wanted = json.loads((out / "key.json").read_text())
    a, b, third = (read_labels(out / name) for name in ("pass_a", "pass_b", "settled"))
    for name, got in (("pass_a", a), ("pass_b", b)):
        if missing := sorted(set(wanted) - set(got)):
            raise SystemExit(f"{name} is missing {len(missing)} labels, such as {missing[:5]}")
    ids = sorted(wanted)
    same, kappa = agreement([a[i]["label"] for i in ids], [b[i]["label"] for i in ids])
    differ = [i for i in ids if a[i]["label"] != b[i]["label"]]
    print(f"{len(ids)} labelled twice: {same:.0%} agree, kappa {kappa:.2f}, {len(differ)} disagree")
    print(f"{'label':10}{'pass a':>8}{'pass b':>8}{'both':>6}")
    for label in LABELS:
        x, y = [a[i]["label"] == label for i in ids], [b[i]["label"] == label for i in ids]
        print(f"{label:10}{sum(x):>8}{sum(y):>8}{sum(p and q for p, q in zip(x, y)):>6}")
    (out / "disagreements.json").write_text(json.dumps({i: [a[i], b[i]] for i in differ}, indent=1))
    final = {i: a[i]["label"] if i not in differ else third.get(i, {}).get("label") for i in ids}
    open_ = sum(v is None for v in final.values())
    if open_:
        print(f"{open_} disagreements still to settle: see {out / 'disagreements.json'}")
        return
    (out / "labels.json").write_text(json.dumps(final, indent=1))
    print("Final:", dict(Counter(final.values()).most_common()))
