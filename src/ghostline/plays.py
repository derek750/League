"""Search for a play described in steps, such as "we backed off from dragon, then took Baron".

Nothing is drawn. What teams did at dragon comes from `ghostline behaviour-trial`, and who took
what from the game state. Everything here runs on this computer.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from typing import Literal, NamedTuple

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from ghostline import config, gamestate, situation, sketch as sk
from ghostline.behaviour_data import NAMES
from ghostline.search import TOOK, clock
from ghostline.windows import folder

ANY = 10**6  # stands in for "no limit" on a count or a gold lead
TACTICS = NAMES["tactic"]
DID = {"hold": "held at", "turn": "turned to fight at", "back_off": "backed off from", "split": "split up at"}
TAKES = TOOK | {"kill": "got a kill"}
MEASURES = {
    "elemental_drakes": "elemental drakes", "elders": "Elder dragons", "barons": "Barons", "heralds": "Heralds",
    "grubs": "grubs", "atakhans": "Atakhans", "players_alive": "players alive", "towers_down": "towers lost",
    "inhibitors_down": "inhibitors down", "gold_lead": "gold lead",
}  # fmt: skip


class _Strict(BaseModel):
    """Every field is always given and no others are allowed, which strict JSON schemas ask for."""

    model_config = ConfigDict(extra="forbid")


class Action(_Strict):
    """What a team did at an objective."""

    who: Literal["us", "them"]
    did: Literal["hold", "turn", "back_off", "split"]
    at: Literal["dragon", "baron"]


class Take(_Strict):
    """Something a team took, destroyed or killed."""

    kind: Literal["dragon", "baron", "herald", "grub", "atakhan", "tower", "inhibitor", "kill"]
    by: Literal["us", "them", "either", "neither"]


class Step(_Strict):
    """Everything here happens, in any order."""

    actions: list[Action]
    taken: list[Take]


class Condition(_Strict):
    """What a team has when the play starts."""

    who: Literal["us", "them"]
    measure: Literal[
        "elemental_drakes", "elders", "barons", "heralds", "grubs", "atakhans", "players_alive",
        "towers_down", "inhibitors_down", "gold_lead",
    ]  # fmt: skip
    low: int | None = Field(description="Smallest value allowed, or null for no lower limit")
    high: int | None = Field(description="Largest value allowed, or null for no upper limit")


class Query(_Strict):
    steps: list[Step] = Field(description="In order. Each happens after the one before")
    state: list[Condition]
    from_minute: int | None = Field(description="Earliest game minute the play may start, or null")
    to_minute: int | None = Field(description="Latest game minute the play may start, or null")
    ignored: list[str] = Field(description="Parts of the sentence that no other field can hold, in the coach's words")


class Event(NamedTuple):
    """One thing that happened, in timeline rows."""

    start: int
    end: int
    text: str
    sure: bool = True
    overlap: int = 0  # how long before the last step ended this may start


@dataclass(frozen=True)
class Play:
    game: str
    view: int  # 0 if blue is "us", 1 if red is
    start: int  # game seconds
    end: int
    steps: list[str]  # "21:14 · We backed off from dragon"
    sure: bool  # False if the data can't tell what a team did


@dataclass(frozen=True)
class _Chain:
    """The steps found so far for one play."""

    start: int
    end: int
    events: tuple[Event, ...]

    @property
    def sure(self) -> bool:
        return all(e.sure for e in self.events)

    @property
    def rank(self) -> tuple[bool, int]:
        """Of two that end together, the sure one is better, then the one that starts later."""
        return self.sure, self.start


def load_tactics(n: int | str | None) -> pl.DataFrame | None:
    """What teams did at dragon: game_id, side, split, approach, phase_s and tactic (-1 is unknown).

    The only place that reads the output of the behaviour work. config.toml says which labels.
    """
    s = config.load()["ask"]
    path = folder(n, "behaviour") / s["tactics_from"] / "sequence.parquet"
    if not path.exists():
        return None
    columns = pl.read_parquet(path, columns=["game_id", "side", "split", "approach", "phase_s", s["tactics"]])
    return columns.rename({s["tactics"]: "tactic"}).sort("approach", "phase_s")


def check(query: Query) -> None:
    """Refuse what can't be searched, rather than quietly search for something else."""
    if any(a.at == "baron" for step in query.steps for a in step.actions):
        raise ValueError("What teams do at Baron isn't worked out yet, only at dragon. Who took Baron can be searched.")
    if any(not step.actions and not step.taken for step in query.steps):
        raise ValueError("One step of the play is empty")
    if query.steps and not query.steps[0].actions and all(t.by == "neither" for t in query.steps[0].taken):
        raise ValueError("A play can't begin with nobody taking something. Say what happened first.")
    if not query.steps and not query.state:
        raise ValueError(
            "Nothing in that can be searched. Try what a team did at dragon, what was taken, or the state of the game."
        )
    _situation(query)


def _situation(query: Query) -> sk.Sketch:
    """The query's conditions, as the sketch that game-state search already reads."""
    asked: dict[str, dict] = {}
    for c in query.state:
        floor = -ANY if c.measure == "gold_lead" else 0
        fields = asked.setdefault(c.who, {})
        if c.measure in fields:
            raise ValueError(f"{MEASURES[c.measure]} is asked for twice for the same team")
        fields[c.measure] = [floor if c.low is None else c.low, ANY if c.high is None else c.high]
    return sk.Sketch("text", [], 0, state=sk.parse_state(asked))


def describe(query: Query) -> str:
    """The query in words, for the coach to check."""
    team = {"us": "we", "them": "they", "either": "either team", "neither": "nobody"}
    steps = []
    for step in query.steps:
        parts = [f"{team[a.who]} {DID[a.did]} {_name(a.at)}" for a in step.actions]
        steps.append(" and ".join(parts + [f"{team[t.by]} {TAKES[t.kind]}" for t in step.taken]))
    out = " → ".join(steps) or "any moment"
    if query.state:
        asked = [f"{'our' if c.who == 'us' else 'their'} {MEASURES[c.measure]}: {_range(c)}" for c in query.state]
        out += ", when " + " and ".join(asked)
    if query.from_minute is not None or query.to_minute is not None:
        until = "the end" if query.to_minute is None else f"{query.to_minute}:00"
        out += f", from {query.from_minute or 0}:00 to {until}"
    return out


def _name(objective: str) -> str:
    return "Baron" if objective == "baron" else objective


def _range(c: Condition) -> str:
    if c.low is None and c.high is None:
        return "any"
    if c.low is None or c.high is None:
        return f"{c.high} or less" if c.low is None else f"{c.low} or more"
    return str(c.low) if c.low == c.high else f"{c.low} to {c.high}"


class Plays:
    def __init__(self, states: gamestate.Situations, games: pl.DataFrame, tactics: pl.DataFrame | None) -> None:
        self.states, self.tactics = states, tactics
        self.games = games.sort("offset").to_dicts()

    @cached_property
    def _visits(self) -> dict[tuple[str, int], list[list[tuple[int, int]]]]:
        """(game, side) -> each visit to the dragon pit, as (second, tactic) in order."""
        out = defaultdict(list)
        rows = self.tactics.group_by("game_id", "side", "approach", maintain_order=True).agg("phase_s", "tactic")
        for game, side, _, seconds, tactics in rows.iter_rows():
            out[game, side].append(list(zip(seconds, tactics)))
        return out

    @cached_property
    def _takes(self) -> dict[tuple[str, int], np.ndarray]:
        """(kind, side) -> the timeline rows at which that side took one."""
        new = np.diff(self.states.taken, axis=0, prepend=0) > 0
        kinds = enumerate(gamestate.TAKEN)
        return {(kind, side): np.flatnonzero(new[:, i, side]) for i, kind in kinds for side in (0, 1)}

    def without_tactics(self, query: Query) -> int:
        """How many games a query about tactics can't look at, because nobody has worked them out there."""
        if self.tactics is None or not any(step.actions for step in query.steps):
            return 0
        known = set(self.tactics["split"].unique())
        return sum(g["split"] not in known for g in self.games)

    def find(self, query: Query) -> list[Play]:
        """Every play that fits, newest games first. Look at `sure` to tell the certain ones apart."""
        check(query)
        if self.tactics is None and any(step.actions for step in query.steps):
            raise ValueError(
                "What teams did at dragon hasn't been worked out here yet. "
                "Run `ghostline behaviour`, then `ghostline behaviour-trial --geometry-only`."
            )
        asked = _situation(query)
        allowed = [self._allowed(query, asked, view) for view in (0, 1)]
        out = []
        for game in reversed(self.games):
            found = []
            for view in (0, 1):
                chains = self._chains(query, game, view) if query.steps else self._begins(allowed[view], game, query)
                # With nothing confirmed, a play is only a visit we can't read. That finds nothing for the coach.
                found += [(c, view) for c in chains if allowed[view][c.start] and any(e.sure for e in c.events)]
            out += self._distinct(found, game)
        return out

    def _allowed(self, query: Query, asked: sk.Sketch, view: int) -> np.ndarray:
        """True at every row where the play may start."""
        keep = situation.fits(self.states, asked, view)
        if query.from_minute is not None:
            keep &= self.states.second >= query.from_minute * 60
        if query.to_minute is not None:
            keep &= self.states.second <= query.to_minute * 60
        return keep

    def _begins(self, allowed: np.ndarray, game: dict, query: Query) -> list[_Chain]:
        """No steps: the moments at which the situation starts to hold."""
        first, last = game["offset"], game["offset"] + game["duration_s"]
        inside = allowed[first : last + 1]
        seconds = config.load()["search"]["default_seconds"]
        text = describe(query).split(", when ")[-1]
        return [
            _Chain(row, min(row + seconds, last), (Event(row, row, text[0].upper() + text[1:]),))
            for row in (first + np.flatnonzero(inside & ~np.concatenate([[False], inside[:-1]]))).tolist()
        ]

    def _chains(self, query: Query, game: dict, view: int) -> list[_Chain]:
        """Every way the steps happen in order. Of those that end together, only the best is kept."""
        within = config.load()["ask"]["within_s"]
        last = game["offset"] + game["duration_s"]
        chains: list[_Chain] | None = None
        for step in query.steps:
            options = [self._actions(a, game, view) for a in step.actions]
            options += [self._taken(t, game, view) for t in step.taken if t.by != "neither"]
            nobody = [self._taken(Take(kind=t.kind, by="either"), game, view) for t in step.taken if t.by == "neither"]
            quiet = [f"Nobody {TAKES[t.kind]} within {within}s" for t in step.taken if t.by == "neither"]
            best: dict[int, _Chain] = {}
            for before in [None] if chains is None else chains:
                for events in _together(options, before.end if before else None, within):
                    start = min(e.start for e in events) if events else before.end
                    limit = min((before.end if before else start) + within, last)
                    if any(start < e.start <= limit for taken in nobody for e in taken):
                        continue
                    events += tuple(Event(start, start, text) for text in quiet)
                    new = _Chain(
                        before.start if before else start, max(e.end for e in events),
                        (before.events if before else ()) + tuple(sorted(events)),
                    )  # fmt: skip
                    if new.end not in best or new.rank > best[new.end].rank:
                        best[new.end] = new
            chains = list(best.values())
        return chains or []

    def _actions(self, a: Action, game: dict, view: int) -> list[Event]:
        """Each time that side did this at dragon, and each visit where we can't tell how it ended."""
        side, wanted = view if a.who == "us" else 1 - view, TACTICS.index(a.did)
        who, first, phase = "We" if a.who == "us" else "They", game["offset"], config.load()["behaviour"]["phase_s"]
        out = []
        for visit in self._visits.get((game["game_id"], side), []):
            runs: list[list[int]] = []
            previous = None
            for second, tactic in visit:
                if tactic == wanted:
                    if previous == wanted:
                        runs[-1][1] = second
                    else:
                        runs.append([second, second])
                if tactic >= 0:  # an unknown phase in the middle doesn't end what they were doing
                    previous = tactic
            # Phases are cut every 5 s but last 10, so a team's next move overlaps the one before it.
            text = f"{who} {DID[a.did]} {_name(a.at)}"
            out += [Event(first + begin, first + end + phase, text, overlap=phase) for begin, end in runs]
            if not runs and visit[-1][1] < 0:
                unclear = f"{who} were at {_name(a.at)}. Too few positions to tell what {who.lower()} did"
                known = [i for i, (_, tactic) in enumerate(visit) if tactic >= 0]
                since = visit[known[-1] + 1 if known else 0][0]  # only the part we can't tell
                out.append(Event(first + since, first + visit[-1][0] + phase, unclear, False, phase))
        return out

    def _taken(self, t: Take, game: dict, view: int) -> list[Event]:
        out = []
        for who, side in (("us", view), ("them", 1 - view)):
            if t.by in (who, "either"):
                rows = self._takes[t.kind, side]
                span = np.searchsorted(rows, [game["offset"], game["offset"] + game["duration_s"] + 1])
                text = f"{'We' if who == 'us' else 'They'} {TAKES[t.kind]}"
                out += [Event(row, row, text) for row in rows[slice(*span)].tolist()]
        return sorted(out)

    def _distinct(self, found: list[tuple[_Chain, int]], game: dict) -> list[Play]:
        """Plays of one game that start close together are one moment, as in the other searches."""
        near, kept = config.load()["search"]["merge_s"], []
        for chain, view in sorted(found, key=lambda f: (not f[0].sure, f[0].start, f[1])):
            if all(abs(chain.start - other.start) >= near for other, _ in kept):
                kept.append((chain, view))
        first = game["offset"]
        return [
            Play(
                game["game_id"], view, c.start - first, c.end - first,
                [f"{clock(e.start - first)} · {e.text}" for e in c.events], c.sure,
            )
            for c, view in sorted(kept, key=lambda f: f[0].start)
        ]  # fmt: skip


def _together(options: list[list[Event]], after: int | None, within: int) -> list[tuple[Event, ...]]:
    """One event from each list, all inside the time limit.

    After an earlier step, the limit runs from its end. In the first step, no two may be further
    apart than that. Something taken at the second the step before ended is part of that step.
    """
    if after is not None:
        options = [
            [e for e in events if e.start > after - e.overlap and after < e.end <= after + within] for events in options
        ]
    out: list[tuple[Event, ...]] = [()]
    for events in options:
        out = [(*chosen, e) for chosen in out for e in events if e not in chosen and (after is not None or _close(chosen, e, within))]
    return out


def _close(chosen: tuple[Event, ...], e: Event, within: int) -> bool:
    return all(max(e.start, other.start) - min(e.end, other.end) <= within for other in chosen)
