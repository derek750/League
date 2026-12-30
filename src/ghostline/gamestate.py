"""The situation at any second of a game: monsters, gold, players alive, and what each team has taken or lost.

Built from the cleaned events only, and only from events up to the second being described.
It never reads the feed's own snapshots, which `ghostline scoreboard` grades it against.
"""

from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import polars as pl

from ghostline import config

UNKNOWN = -1
ALIVE, UPCOMING, GONE = 0, 1, 2
STATUS = ("alive", "upcoming", "gone")
MONSTERS = ("dragon", "baron", "herald")
SIDES = ("blue", "red")
TAKEN = ("dragon", "baron", "herald", "grub", "atakhan", "tower", "inhibitor", "kill")
# What is counted for each side. Towers and inhibitors are that side's own, now down.
COUNTS = ("drakes", "alive", "towers", "barons", "heralds", "grubs", "atakhans", "elders", "inhibitors")
TALLIES = {"baron": "barons", "herald": "heralds", "grub": "grubs", "atakhan": "atakhans"}
NO_GOLD = np.iinfo(np.int32).min  # the gold lead can be -1, so UNKNOWN won't do
HERALD_LEAVES_S = 15  # Baron takes over the pit: an unkilled Herald leaves this long before it spawns
SAME_MOMENT_S = 2  # a countdown this close to a kill is the one that the kill started


def pit_of(monster: str | None) -> str | None:
    """Which of the three tracked monsters this is. Elder shares the dragon pit."""
    if monster is None:
        return None
    if monster.endswith(("Drake", "elderDragon")):
        return "dragon"
    return {"baron": "baron", "riftHerald": "herald"}.get(monster)


class Replay:
    """One game's situation, built by applying its cleaned events in order.

    sides maps every team and player id to 0 (blue) or 1 (red).
    """

    def __init__(self, sides: dict[str, int]) -> None:
        self.sides, self.offsets = sides, config.load()["spawns"]
        self.dead: set[str] = set()
        self.taken = {name: [0, 0] for name in ("drakes", "elders", *TALLIES.values())}
        self.down: dict[str, list[set[str]]] = {"tower": [set(), set()], "inhibitor": [set(), set()]}
        self.gold = None  # (clock, blue's lead) the last time the feed said
        self.gold_lasts = config.load()["gold"]["max_age_s"]
        self.due = dict.fromkeys(MONSTERS)  # game second it is, or was, on the map
        self.set_at = dict.fromkeys(MONSTERS)  # when the countdown behind due started
        self.pending = dict.fromkeys(MONSTERS)  # (set at, due) of a countdown still waiting for its kill
        self.heard = dict.fromkeys(MONSTERS, False)
        self.killed = dict.fromkeys(MONSTERS, False)
        self.first_baron = None

    def apply(self, event: dict) -> None:
        kind, target, clock = event["kind"], event["target_id"], event["clock_s"]
        if event["blue_gold"] is not None and event["red_gold"] is not None:
            self.gold = clock, event["blue_gold"] - event["red_gold"]
        side = self.sides.get(event["team_id"])
        if kind in TALLIES and side is not None:
            self.taken[TALLIES[kind]][side] += 1
        if kind == "countdown":
            pit = pit_of(event["monster"])
            if pit and event["seconds"] > 0:  # zero or less only clears a finished clock
                due = max(clock, 0) + event["seconds"]  # it never starts before the game does
                if self.due[pit] is not None and self.due[pit] <= clock:
                    # The monster is on the map, so this belongs to a kill the feed lists next.
                    self.pending[pit] = (clock, due)
                else:
                    self.due[pit], self.set_at[pit] = due, clock
                self.heard[pit] = True
                if pit == "baron" and self.first_baron is None:
                    self.first_baron = due
        elif kind == "spawn":
            if pit := pit_of(event["monster"]):
                if self.due[pit] is None:  # no countdown, but the spawn event shows it is seconds away
                    self.due[pit] = clock + self.offsets[pit]
                self.heard[pit] = True
        elif kind in MONSTERS:
            self.killed[kind] = self.heard[kind] = True
            if self.pending[kind]:
                (self.set_at[kind], self.due[kind]), self.pending[kind] = self.pending[kind], None
            elif self.set_at[kind] is None or self.set_at[kind] < clock - SAME_MOMENT_S:
                self.due[kind] = self.set_at[kind] = None  # the countdown that ran out, not a new one
            if kind == "dragon" and side is not None:
                self.taken["elders" if "ElderDragon" in event["type"] else "drakes"][side] += 1
        elif kind == "kill":
            self.dead.add(target)
        elif kind == "respawn":
            self.dead.discard(target)
        elif kind in ("tower", "tower_respawn", "inhibitor", "inhibitor_respawn"):
            down = self.down[kind.removesuffix("_respawn")][SIDES.index(target.split("-")[0])]
            down.discard(target) if kind.endswith("_respawn") else down.add(target)

    def monster(self, pit: str, clock: int) -> tuple[int, int]:
        """Status, and the seconds until it is on the map (0 if it is, UNKNOWN if nobody said)."""
        if pit == "herald":
            left = self.first_baron is not None and clock >= self.first_baron - HERALD_LEAVES_S
            if self.killed[pit] or left:
                return GONE, UNKNOWN
        if not self.heard[pit]:
            return UNKNOWN, UNKNOWN
        waiting = self.pending[pit]  # a second later, it counts even if no kill line ever came
        due = waiting[1] if waiting and clock > waiting[0] else self.due[pit]
        if due is None:
            return UPCOMING, UNKNOWN
        return (ALIVE, 0) if clock >= due else (UPCOMING, due - clock)

    def read(self, clock: int) -> dict:
        out = {}
        for pit in MONSTERS:
            out[pit], out[f"{pit}_in"] = self.monster(pit, clock)
        dead = [0, 0]
        for player in self.dead:
            dead[self.sides[player]] += 1
        out["alive"] = [5 - d for d in dead]
        out["towers"], out["inhibitors"] = ([len(d) for d in self.down[kind]] for kind in ("tower", "inhibitor"))
        out |= {name: list(count) for name, count in self.taken.items()}
        fresh = self.gold is not None and clock - max(self.gold[0], 0) <= self.gold_lasts
        out["gold"] = self.gold[1] if fresh else None
        return out


def taker(event: dict, sides: dict[str, int]) -> int | None:
    """The side that took this. For kills and structures, the side that didn't lose it."""
    if event["kind"] == "kill":
        lost = sides.get(event["target_id"])
    elif event["kind"] in ("tower", "inhibitor"):
        lost = SIDES.index(event["target_id"].split("-")[0])
    else:
        return sides.get(event["team_id"])
    return None if lost is None else 1 - lost


@dataclass
class Situations:
    """The situation at every row of the timeline. Padding rows between games are unknown."""

    status: np.ndarray  # [rows, monster]
    timer: np.ndarray  # [rows, monster] seconds until on the map
    drakes: np.ndarray  # [rows, side] elemental drakes taken
    alive: np.ndarray  # [rows, side] players alive
    towers: np.ndarray  # [rows, side] that side's towers now down
    barons: np.ndarray  # [rows, side] how many that side has taken this game, as for the next four
    heralds: np.ndarray
    grubs: np.ndarray
    atakhans: np.ndarray
    elders: np.ndarray
    inhibitors: np.ndarray  # [rows, side] that side's inhibitors now down
    gold: np.ndarray  # [rows] gold blue has earned minus red's, or NO_GOLD
    taken: np.ndarray  # [rows, len(TAKEN), side] how many taken up to and including this second, all games so far
    last: np.ndarray  # [rows] the last row of the same game
    newest: np.ndarray  # [rows] the game's place, 0 for the newest
    second: np.ndarray  # [rows] the game clock

    @classmethod
    def empty(cls, rows: int) -> "Situations":
        small = lambda *shape: np.full((rows, *shape), UNKNOWN, np.int8)
        return cls(
            status=small(3), timer=np.full((rows, 3), UNKNOWN, np.int16), **{name: small(2) for name in COUNTS},
            gold=np.full(rows, NO_GOLD, np.int32), taken=np.zeros((rows, len(TAKEN), 2), np.int32),
            last=np.arange(rows), newest=np.zeros(rows, np.int32), second=np.zeros(rows, np.int32),
        )  # fmt: skip

    def save(self, out: Path) -> None:
        np.savez(out / "situations.npz", **{f.name: getattr(self, f.name) for f in fields(self)})

    @classmethod
    def load(cls, out: Path) -> "Situations":
        saved = np.load(out / "situations.npz")
        return cls(*(saved[f.name] for f in fields(cls)))

    def slice(self, first: int, last: int) -> "Situations":
        cut = {f.name: getattr(self, f.name)[first:last] for f in fields(self)}
        return Situations(**cut | {"last": cut["last"] - first})

    def read(self, row: int) -> dict:
        out = {}
        for i, pit in enumerate(MONSTERS):
            out[pit], out[f"{pit}_in"] = int(self.status[row, i]), int(self.timer[row, i])
        for name in COUNTS:
            out[name] = [int(x) for x in getattr(self, name)[row]]
        out["gold"] = None if self.gold[row] == NO_GOLD else int(self.gold[row])
        return out


def build(rows: int, games: list[dict], events: dict[str, list[dict]], sides: dict[str, dict]) -> Situations:
    """games need game_id, offset and duration_s, oldest first. Events are in game-clock order."""
    out = Situations.empty(rows)
    counts = {name: getattr(out, name) for name in COUNTS}
    for place, game in enumerate(reversed(games)):
        out.newest[game["offset"] : game["offset"] + game["duration_s"] + 1] = place
    for game in games:
        first, length, key = game["offset"], game["duration_s"] + 1, game["game_id"]
        replay, todo, at = Replay(sides[key]), events.get(key, []), 0
        for clock in range(length):
            while at < len(todo) and todo[at]["clock_s"] <= clock:
                e = todo[at]
                replay.apply(e)
                if e["kind"] in TAKEN and (side := taker(e, sides[key])) is not None:
                    out.taken[first + clock, TAKEN.index(e["kind"]), side] += 1
                at += 1
            now, row = replay.read(clock), first + clock
            out.status[row] = [now[m] for m in MONSTERS]
            out.timer[row] = [now[f"{m}_in"] for m in MONSTERS]
            for name, count in counts.items():
                count[row] = now[name]
            if now["gold"] is not None:
                out.gold[row] = now["gold"]
        out.last[first : first + length] = first + length - 1
        out.second[first : first + length] = np.arange(length)
    np.cumsum(out.taken, axis=0, out=out.taken)
    return out


def game_sides(games: list[dict], players: list[tuple[str, str, str, str]]) -> dict[str, dict[str, int]]:
    """Which side every team and player of each game is on, from (game, team, side, player) rows."""
    sides: dict[str, dict[str, int]] = {g["game_id"]: {} for g in games}
    for game, team, side, player in players:
        if game in sides:
            sides[game].update({team: SIDES.index(side), player: SIDES.index(side)})
    return sides


def load_events(clean: Path, games: list[str]) -> dict[str, list[dict]]:
    """Each game's cleaned events in game-clock order."""
    events = pl.read_parquet(clean / "events.parquet").filter(pl.col("game_id").is_in(games))
    events = events.sort("game_id", "clock_s", "seq", maintain_order=True)
    return {key[0]: frame.to_dicts() for key, frame in events.partition_by("game_id", as_dict=True).items()}


def living(clean: Path, games: pl.DataFrame, rows: int) -> np.ndarray:
    """[rows, 10] who is alive, from kills and respawns. The positions only say so while a player is seen."""
    from ghostline.roles import ROLES

    slot = pl.col("role").replace_strict({r: i for i, r in enumerate(ROLES)}, return_dtype=pl.Int64) + 5 * (pl.col("side") == "red")
    people = pl.scan_parquet(clean / "participants.parquet").select("game_id", target_id="player_id", slot=slot)
    events = (
        pl.scan_parquet(clean / "events.parquet").filter(pl.col("kind").is_in(["kill", "respawn"]))
        .join(people, on=["game_id", "target_id"]).join(games.lazy().select("game_id", "offset", "duration_s"), on="game_id")
        .filter(pl.col("clock_s").is_between(0, pl.col("duration_s"))).sort("game_id", "slot", "clock_s", "seq")
        .with_columns(first=pl.col("offset") + pl.col("clock_s"), end=pl.col("offset") + pl.col("duration_s") + 1)
        .with_columns(until=pl.col("first").shift(-1).over("game_id", "slot").fill_null(pl.col("end")))
        .filter(pl.col("kind") == "kill").select("slot", "first", "until").collect()
    )  # fmt: skip
    out = np.ones((rows, 10), bool)
    for one, first, until in events.iter_rows():
        out[first:until, one] = False
    return out
