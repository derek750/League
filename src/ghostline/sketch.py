"""Sketches: what a coach draws, and the situation they ask for, read from JSON."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ghostline import config
from ghostline.gamestate import MONSTERS, STATUS, TAKEN
from ghostline.roles import ROLES
from ghostline.windows import MISSING, Timeline

# Each team's field in a sketch, and the count behind it.
COUNTS = {
    "elemental_drakes": "drakes", "elders": "elders", "barons": "barons", "heralds": "heralds", "grubs": "grubs",
    "atakhans": "atakhans", "players_alive": "alive", "towers_down": "towers", "inhibitors_down": "inhibitors",
}  # fmt: skip
LEADS = ("gold_lead", "alive_lead")  # that team's number minus the other's, so it can be below zero
TAKERS = ("us", "them", "either", "neither")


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
    state: dict = field(default_factory=dict)  # must be true when the play starts
    outcomes: list[tuple[str, str]] = field(default_factory=list)  # (kind, taken by) during the play
    prefer: dict = field(default_factory=dict)  # like state, but only moves results up

    @property
    def asks_about_the_game(self) -> bool:
        return bool(self.state or self.outcomes or self.prefer)


def _clock(text: str) -> int:
    minutes, seconds = text.split(":")
    return int(minutes) * 60 + int(seconds)


def _only(raw: dict, allowed, where: str) -> None:
    """Stop on a misspelt field, which would otherwise be silently ignored."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be a set of named fields")
    if wrong := [k for k in raw if k not in allowed]:
        raise ValueError(f"{where} has no field {', '.join(map(repr, wrong))}. It takes {', '.join(allowed)}.")


def _range(value, where: str) -> tuple[int, int]:
    """A number means exactly that many. [low, high] means anything from low to high."""
    pair = value if isinstance(value, list) else [value, value]
    if len(pair) != 2 or not all(type(x) is int and x >= 0 for x in pair) or pair[0] > pair[1]:
        raise ValueError(f"{where} takes a whole number, or [lowest, highest]")
    return pair[0], pair[1]


def _lead(value, where: str) -> tuple[int, int]:
    """[low, high], below zero when that team is behind. A lone amount of gold would match almost nothing."""
    if not (isinstance(value, list) and len(value) == 2 and all(type(x) is int for x in value) and value[0] <= value[1]):
        raise ValueError(f"{where} takes [lowest, highest], such as [1000, 3000], or [-3000, -1000] when behind")
    return value[0], value[1]


def parse_state(raw: dict, where: str = "state", statuses: bool = True) -> dict:
    """Check the conditions under state or prefer, and put every number as a (low, high) range."""
    _only(raw, (*MONSTERS, "us", "them"), where)
    out = {}
    for key, asked in raw.items():
        here = f"{where}.{key}"
        if key in ("us", "them"):
            _only(asked, (*COUNTS, *LEADS), here)
            out[key] = {n: (_lead if n in LEADS else _range)(v, f"{here}.{n}") for n, v in asked.items()}
        else:
            _only(asked, ("status", "spawn_in_s") if statuses else ("spawn_in_s",), here)
            out[key] = {}
            if "status" in asked:
                allowed = STATUS if key == "herald" else STATUS[:2]  # only Herald can be gone for good
                if asked["status"] not in allowed:
                    raise ValueError(f"{here}.status must be one of {', '.join(allowed)}")
                out[key]["status"] = asked["status"]
            if "spawn_in_s" in asked:
                out[key]["spawn_in_s"] = _range(asked["spawn_in_s"], f"{here}.spawn_in_s")
                if asked.get("status", "upcoming") != "upcoming":
                    raise ValueError(f"{here}: a spawn timer only goes with an upcoming monster")
        if not out[key]:
            raise ValueError(f"{here} asks for nothing")
    return out


def parse_outcomes(raw: list) -> list[tuple[str, str]]:
    out = []
    for item in raw:
        _only(item, ("kind", "taken_by"), "outcomes")
        kind, by = item.get("kind"), item.get("taken_by")
        if kind not in TAKEN or by not in TAKERS:
            raise ValueError(f"an outcome takes a kind ({', '.join(TAKEN)}) and taken_by ({', '.join(TAKERS)})")
        out.append((kind, by))
    return out


def parse(raw: dict) -> Sketch:
    """Read a sketch. Draw players, ask for a situation, or both.

    {"name": "Bot dive", "seconds": 15, "clock": ["5:00", "14:00"], "contains": ["tower"],
     "us": [{"role": "jungle", "path": [[0.6, 0.3], [0.85, 0.12]]}], "them": [...],
     "state": {"dragon": {"status": "upcoming", "spawn_in_s": [20, 40]}, "them": {"elemental_drakes": 2}},
     "outcomes": [{"kind": "dragon", "taken_by": "them"}], "prefer": {"us": {"elemental_drakes": 2}}}
    """
    _only(raw, ("name", "seconds", "clock", "contains", "us", "them", "state", "outcomes", "prefer"), "a sketch")
    seconds = float(raw.get("seconds") or config.load()["search"]["default_seconds"])
    players = []
    for team, side in enumerate(("us", "them")):
        for p in raw.get(side, []):
            _only(p, ("role", "path", "times"), f"a player under {side}")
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
    clock = tuple(_clock(c) for c in raw["clock"]) if raw.get("clock") else None
    s = Sketch(
        raw.get("name", "sketch"), players, seconds, clock, raw.get("contains", []),
        parse_state(raw.get("state", {})), parse_outcomes(raw.get("outcomes", [])),
        parse_state(raw.get("prefer", {}), "prefer", statuses=False),
    )  # fmt: skip
    if not players and not s.asks_about_the_game:
        raise ValueError(f"{raw.get('name')}: draw at least one player, or ask for a situation")
    return s


def load(path: Path) -> Sketch:
    return parse(json.loads(path.read_text(encoding="utf-8")))


def slot(view: int, team: int, role: int) -> int:
    """Timeline slot of a player. View 0 has blue as us, view 1 has red as us."""
    return role + 5 * (view ^ team)


def is_missing(timeline: Timeline) -> np.ndarray:
    return timeline.state == MISSING
