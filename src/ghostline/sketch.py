"""Sketches: what a coach draws, read from JSON."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ghostline import config
from ghostline.roles import ROLES
from ghostline.windows import MISSING, Timeline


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

    Path points are spread evenly over the play, unless "times" gives a second for each.
    """
    seconds = float(raw.get("seconds") or config.load()["search"]["default_seconds"])
    players = []
    for team, side in enumerate(("us", "them")):
        for p in raw.get(side, []):
            path = p["path"] if len(p["path"]) > 1 else p["path"] * 2  # one point means standing still
            if not all(0 <= c <= 1 for point in path for c in point):
                raise ValueError(f"{raw.get('name')}: path points must be between 0 and 1")
            times = p.get("times")
            if times is None or len(p["path"]) == 1:
                times = np.linspace(0, seconds, len(path))
            elif len(times) != len(path) or sorted(times) != list(times) or not 0 <= times[0] <= times[-1] <= seconds:
                raise ValueError(f"{raw.get('name')}: times must rise from 0 to the length, one for each point")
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


def is_missing(timeline: Timeline) -> np.ndarray:
    return timeline.state == MISSING
