"""Sketches: what a coach draws, read from JSON or simulated from a real window."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ghostline import config
from ghostline.geometry import mirror_uv
from ghostline.roles import ROLES
from ghostline.windows import MISSING, OBSERVED, Timeline


@dataclass
class Drawn:
    """One drawn player. The team is 0 for us and 1 for them. We always start bottom-left."""

    team: int
    points: list[tuple[float, float, float]]  # (seconds from the start of the play, u, v)
    role: int | None = None


@dataclass
class Sketch:
    name: str
    players: list[Drawn]
    seconds: float
    clock: tuple[int, int] | None = None  # only moments starting in this range of game time
    contains: list[str] = field(default_factory=list)  # only windows with one of these events


def _clock(text: str) -> int:
    minutes, seconds = text.split(":")
    return int(minutes) * 60 + int(seconds)


def parse(raw: dict) -> Sketch:
    """Read a sketch. Only the players are required.

    {"name": "Bot dive", "seconds": 15, "clock": ["5:00", "14:00"], "contains": ["tower"],
     "us": [{"role": "jungle", "path": [[0.6, 0.3], [0.85, 0.12]]}], "them": [...]}
    """
    seconds = float(raw.get("seconds") or config.load()["search"]["default_seconds"])
    players = []
    for team, side in enumerate(("us", "them")):
        for p in raw.get(side, []):
            path = p["path"] if len(p["path"]) > 1 else p["path"] * 2  # one point means standing still
            if not all(0 <= c <= 1 for point in path for c in point):
                raise ValueError(f"{raw.get('name')}: path points must be between 0 and 1")
            times = np.linspace(0, seconds, len(path))
            role = ROLES.index(p["role"]) if p.get("role") else None
            players.append(Drawn(team, [(float(t), *xy) for t, xy in zip(times, path)], role))
        labelled = [p.role for p in players if p.team == team and p.role is not None]
        if len(labelled) != len(set(labelled)) or sum(p.team == team for p in players) > 5:
            raise ValueError(f"{raw.get('name')}: a team has at most five players and one of each role")
    if not players:
        raise ValueError(f"{raw.get('name')}: draw at least one player")
    clock = tuple(_clock(c) for c in raw["clock"]) if raw.get("clock") else None
    return Sketch(raw.get("name", "sketch"), players, seconds, clock, raw.get("contains", []))


def load(path: Path) -> Sketch:
    return parse(json.loads(path.read_text()))


def slot(view: int, team: int, role: int) -> int:
    """Timeline slot of a player. View 0 has blue as us, view 1 has red as us."""
    return role + 5 * (view ^ team)


def simulate(timeline: Timeline, row: int, view: int, rng: np.random.Generator) -> tuple[Sketch, tuple[int, int]] | None:
    """Fake a coach's sketch of one real window. Returns it with the rows the play covers.

    Keeps 2-5 players, cuts each path to a start and an end, adds noise, and sometimes
    drops the role labels. Returns None if too few players were seen.
    """
    s, length = config.load()["simulate"], config.load()["windows"]["length_s"]
    seconds = int(rng.integers(s["min_play_s"], length + 1)) if rng.random() < 0.5 else length
    first = row + int(rng.integers(0, length - seconds + 1))
    part = slice(first, first + seconds + 1)
    usable = (timeline.state[part] == OBSERVED) & timeline.alive[part]
    seen = np.flatnonzero(usable.sum(0) >= 2)
    want = int(rng.integers(s["players"][0], s["players"][1] + 1))
    if len(seen) < want:
        return None
    labelled = rng.random() >= s["drop_roles"]
    players = []
    for j in rng.permutation(seen)[:want]:
        times = np.flatnonzero(usable[:, j])[[0, -1]]
        points = []
        for t in times:
            u, v = timeline.uv[first + t, j].astype(float)
            if view:
                u, v = mirror_uv(u, v)
            u, v = np.clip(np.array([u, v]) + rng.normal(0, s["position_noise"], 2), 0, 1)
            points.append((float(np.clip(t + rng.normal(0, s["time_noise_s"]), 0, seconds)), float(u), float(v)))
        if points[0][0] > points[1][0]:
            points = [(points[1][0], *points[0][1:]), (points[0][0], *points[1][1:])]
        players.append(Drawn(int(j >= 5) ^ view, points, int(j % 5) if labelled else None))
    return Sketch("simulated", players, seconds), (first, first + seconds)


def is_missing(timeline: Timeline) -> np.ndarray:
    return timeline.state == MISSING
