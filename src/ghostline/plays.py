"""Search for a play described in steps, such as "we backed off from dragon, then took Baron".

Nothing is drawn. What teams did at dragon and Baron and where everyone was come from
`ghostline tactics`, and who took what from the game state. Everything here runs on this computer.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import cache, cached_property
from typing import Literal, NamedTuple

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from ghostline import config, gamestate, situation, sketch as sk, tactics as tree
from ghostline.behaviour_data import NAMES
from ghostline.roles import ROLES
from ghostline.search import TOOK, clock
from ghostline.tactic_facts import AREAS, UNSEEN
from ghostline.windows import folder

ANY = 10**6  # stands in for "no limit" on a count or a gold lead
TACTICS = tuple(tree.NODES)
DID = {name: node.phrase for name, node in tree.NODES.items()}
TAKES = TOOK | {"kill": "got a kill"}
MEASURES = {
    "elemental_drakes": "elemental drakes", "elders": "Elder dragons", "barons": "Barons", "heralds": "Heralds",
    "grubs": "grubs", "atakhans": "Atakhans", "players_alive": "players alive", "towers_down": "towers lost",
    "inhibitors_down": "inhibitors down", "gold_lead": "gold lead",
    "alive_lead": "lead in players alive",
}  # fmt: skip
WHERE = {
    "dragon": "at dragon", "baron": "at Baron", "top": "top", "mid": "mid", "bot": "bot", "jungle": "in the jungle or river",
    "own_base": "in their own base", "enemy_base": "in the enemy base",
}  # fmt: skip
PLAYER = {"top": "top laner", "jungle": "jungler", "mid": "mid laner", "bot": "bot laner", "support": "support"}


class _Strict(BaseModel):
    """Every field is always given and no others are allowed, which strict JSON schemas ask for."""

    model_config = ConfigDict(extra="forbid")


class Action(_Strict):
    """What a team did at an objective."""

    who: Literal["us", "them"]
    did: Literal[*TACTICS]
    at: Literal["dragon", "baron"]


class Take(_Strict):
    """Something a team took, destroyed or killed."""

    kind: Literal["dragon", "baron", "herald", "grub", "atakhan", "tower", "inhibitor", "kill"]
    by: Literal["us", "them", "either", "neither"]


class Condition(_Strict):
    """What a team has at one moment."""

    who: Literal["us", "them"]
    measure: Literal[
        "elemental_drakes", "elders", "barons", "heralds", "grubs", "atakhans", "players_alive",
        "towers_down", "inhibitors_down", "gold_lead", "alive_lead",
    ]  # fmt: skip
    low: int | None = Field(description="Smallest value allowed, or null for no lower limit")
    high: int | None = Field(description="Largest value allowed, or null for no upper limit")


class Presence(_Strict):
    """How many living players of a team are in one part of the map."""

    who: Literal["us", "them"]
    role: Literal["top", "jungle", "mid", "bot", "support"] | None = Field(description="Only this player, or null for the whole team")
    area: Literal["dragon", "baron", "top", "mid", "bot", "jungle", "own_base", "enemy_base"]
    low: int | None = Field(description="Fewest players there, or null for no lower limit")
    high: int | None = Field(description="Most players there, or null for no upper limit")


class Step(_Strict):
    """One moment of the play. Movements share one phase. Takes may occur in either order."""

    actions: list[Action]
    taken: list[Take]
    meanwhile: list[Take] = Field(description="Taken during the actions of this step, not after them")
    state: list[Condition] = Field(description="What must be true when this step starts")
    present: list[Presence] = Field(description="Where players must be when this step starts")


class Query(_Strict):
    steps: list[Step] = Field(description="In order. Each happens after the one before")
    state: list[Condition] = Field(description="What must be true when the whole play starts")
    from_minute: int | None = Field(description="Earliest game minute the play may start, or null")
    to_minute: int | None = Field(description="Latest game minute the play may start, or null")
    ignored: list[str] = Field(description="Parts of the sentence that no other field can hold, in the coach's words")


AFTER = {
    tree.YES: " and didn't go back in", tree.NO: ", but went back in later",
    tree.UNKNOWN: ", then too few positions to tell if they went back in",
}  # fmt: skip


class Event(NamedTuple):
    """One thing that happened, in timeline rows."""

    start: int
    end: int
    text: str
    sure: bool = True
    overlap: int = 0  # how long before the last step ended this may start
    context: bool = False  # it only describes the moment of a step, so it can't confirm a play alone
    returned: int = 0  # they gave ground here but went back in, in a fight that ended at this row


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
    clear: bool = True  # whether the data shows anything of the last step

    @property
    def sure(self) -> bool:
        return all(e.sure for e in self.events)

    @property
    def returned(self) -> int:
        """Where the last fight ended in which a team gave ground but went back in, or 0."""
        return max(e.returned for e in self.events)

    @property
    def rank(self) -> tuple[bool, bool, int]:
        """Of two that end together, the sure one is better, then one where giving ground lasted, then the later start."""
        return self.sure, not self.returned, self.start


def load_tactics(n: int | str | None) -> pl.DataFrame | None:
    """Prefer overlapping movement predicates. Older installations can search the original four actions."""
    s = config.load()["ask"]
    if s["use_tree"]:
        path = folder(n, "tactics") / "sequence.parquet"
        if path.is_file():
            return pl.read_parquet(path).sort("game_id", "side", "phase_s")
    path = folder(n, "behaviour") / s["tactics_from"] / "sequence.parquet"
    if not path.exists():
        return None
    columns = pl.read_parquet(path, columns=["game_id", "side", "split", "approach", "phase_s", s["tactics"]])
    return columns.rename({s["tactics"]: "tactic"}).sort("approach", "phase_s")


def load_areas(n: int | str | None) -> np.ndarray | None:
    """Which part of the map each player is in, every second. Read from disk only where it is needed."""
    path = folder(n, "tactics") / "areas.npy"
    return np.load(path, mmap_mode="r") if path.is_file() else None


def check(query: Query) -> None:
    """Refuse what can't be searched, rather than quietly search for something else."""
    if any(not (step.actions or step.taken or step.meanwhile or step.state or step.present) for step in query.steps):
        raise ValueError("One step of the play is empty")
    for step in query.steps:
        for who in ("us", "them"):
            names = [a.did for a in step.actions if a.who == who]
            if len(set(names)) != len(names) or any(len(set(names).intersection(group)) > 1 for group in tree.EXCLUSIVE):
                raise ValueError("Use separate steps for repeated or contradictory movement")
            if len({a.at for a in step.actions if a.who == who}) > 1:
                raise ValueError("One team can't be at dragon and Baron in the same step. Use separate steps.")
        if step.meanwhile and not step.actions:
            raise ValueError("Something taken meanwhile needs a movement that it happened during")
        for p in step.present:
            low, high = _limits(p)
            if not 0 <= low <= high or (low, high) == (0, ANY):
                raise ValueError(f"How many players are {WHERE[p.area]} needs a lowest or highest number, lowest first")
        _situation(step.state)
    first = query.steps[0] if query.steps else None
    if first and not first.actions and first.taken and all(t.by == "neither" for t in first.taken):
        raise ValueError("A play can't begin with nobody taking something. Say what happened first.")
    if not query.steps and not query.state:
        raise ValueError(
            "Nothing in that can be searched. Try what a team did at dragon or Baron, what was taken, "
            "where players were, or the state of the game."
        )
    _situation(query.state)


def _situation(conditions: list[Condition]) -> sk.Sketch:
    """Conditions on the game, as the sketch that game-state search already reads."""
    asked: dict[str, dict] = {}
    for c in conditions:
        floor = -ANY if c.measure in sk.LEADS else 0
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
        parts += [f"{team[t.by]} {TAKES[t.kind]}" for t in step.taken]
        during = [f"{team[t.by]} {TAKES[t.kind]}" for t in step.meanwhile]
        during += [_where(p) for p in step.present] + [_asked(c) for c in step.state]
        steps.append(" while ".join(filter(None, (" and ".join(parts), " and ".join(during)))))
    out = " → ".join(steps) or "any moment"
    if query.state:
        out += ", when " + " and ".join(map(_asked, query.state))
    if query.from_minute is not None or query.to_minute is not None:
        until = "the end" if query.to_minute is None else f"{query.to_minute}:00"
        out += f", from {query.from_minute or 0}:00 to {until}"
    return out


def _name(objective: str) -> str:
    return "Baron" if objective == "baron" else objective


def _asked(c: Condition) -> str:
    return f"{'our' if c.who == 'us' else 'their'} {MEASURES[c.measure]}: {_range(c)}"


def _where(p: Presence) -> str:
    """Such as "2 or more of them are bot", or "our jungler is not at dragon"."""
    if p.role is None:
        return f"{_range(p)} of {p.who} {'is' if _limits(p) == (1, 1) else 'are'} {_place(p)}"
    return f"{'our' if p.who == 'us' else 'their'} {PLAYER[p.role]} is {'' if _limits(p)[0] else 'not '}{_place(p)}"


def _place(p: Presence) -> str:
    return WHERE[p.area].replace("their", "our") if p.who == "us" else WHERE[p.area].replace("the enemy", "our")


def _limits(p: Presence) -> tuple[int, int]:
    return 0 if p.low is None else p.low, ANY if p.high is None else p.high


def _range(c: Condition | Presence) -> str:
    if c.low is None and c.high is None:
        return "any"
    if c.low is None or c.high is None:
        return f"{c.high} or less" if c.low is None else f"{c.low} or more"
    return str(c.low) if c.low == c.high else f"{c.low} to {c.high}"


def presence_votes(areas: np.ndarray, p: Presence, rows: slice, view: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per second: whether enough and not too many are there, how many are, and how many could be."""
    side = view if p.who == "us" else 1 - view
    slots = slice(5 * side, 5 * side + 5) if p.role is None else [5 * side + ROLES.index(p.role)]
    base = {"own_base": ("blue_base", "red_base")[side], "enemy_base": ("red_base", "blue_base")[side]}
    at = areas[rows][:, slots]
    there, unseen = (at == AREAS.index(base.get(p.area, p.area))).sum(1), (at == UNSEEN).sum(1)
    low, high = _limits(p)
    yes, no = (there >= low) & (there + unseen <= high), (there > high) | (there + unseen < low)
    return np.where(yes, tree.YES, np.where(no, tree.NO, tree.UNKNOWN)), there, unseen


class Plays:
    def __init__(
        self, states: gamestate.Situations, games: pl.DataFrame, tactics: pl.DataFrame | None, areas: np.ndarray | None = None
    ) -> None:  # fmt: skip
        self.states, self.tactics, self.areas = states, tactics, areas
        self.games = games.sort("offset").to_dicts()
        self._fights: dict[tuple[str, int, str], dict[int, tree.Fight]] = {}  # worked out as games are searched

    @property
    def _tree(self):
        return self.tactics is not None and "is_setup" in self.tactics.columns

    @cached_property
    def _phases(self) -> dict[tuple[str, int, str], dict[int, "_Row"]]:
        """(game, side, objective) -> second -> that phase. Actions together must share the very same second."""
        by_game, column = defaultdict(dict), cache(lambda name: self.tactics[name].to_list())
        for i, (game, side, place, second) in enumerate(self.tactics.select("game_id", "side", "place", "phase_s").iter_rows()):
            by_game[game, side, place][second] = _Row(column, i)
        return by_game

    def _fight(self, key: tuple[str, int, str], second: int) -> tree.Fight:
        """The whole fight this phase is part of, and whether the team stayed away after it."""
        if key not in self._fights:
            self._fights[key] = tree.follow(self._phases[key])
        return self._fights[key][second]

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
                "Run `ghostline behaviour`, then `ghostline tactics` (legacy: `ghostline behaviour-trial --geometry-only`)."
            )
        if self._tree and "place" not in self.tactics.columns:
            raise ValueError("The tactics were built by an older version. Run ghostline tactics again.")
        if not self._tree and any(a.at == "baron" for step in query.steps for a in step.actions):
            raise ValueError("What teams did at Baron isn't worked out here yet. Enable ask.use_tree and run ghostline tactics.")
        if not self._tree and any(a.did not in NAMES["tactic"] for step in query.steps for a in step.actions):
            raise ValueError("This action requires the component tree. Enable ask.use_tree and run ghostline tactics.")
        if any(step.present for step in query.steps) and (self.areas is None or len(self.areas) != len(self.states.last)):
            raise ValueError("Where players were hasn't been worked out here yet. Run ghostline tactics.")
        asked = _situation(query.state)
        allowed = [self._allowed(query, asked, view) for view in (0, 1)]
        holds = [[situation.fits(self.states, _situation(s.state), view) if s.state else None for s in query.steps] for view in (0, 1)]
        out = []
        for game in reversed(self.games):
            found = []
            for view in (0, 1):
                chains = self._chains(query, game, view, allowed[view], holds[view]) if query.steps else self._begins(allowed[view], game, query)
                # With nothing confirmed, a play is only a visit we can't read. That finds nothing for the coach.
                found += [(c, view) for c in chains if allowed[view][c.start] and any(e.sure and not e.context for e in c.events)]
            out += self._distinct(found, game, query)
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

    def _chains(self, query: Query, game: dict, view: int, allowed: np.ndarray, holds: list[np.ndarray | None]) -> list[_Chain]:
        """Every way the steps happen in order. Of those that end together, only the best is kept."""
        within = config.load()["ask"]["within_s"]
        last = game["offset"] + game["duration_s"]
        chains: list[_Chain] | None = None
        for i, (step, true) in enumerate(zip(query.steps, holds)):
            if self._tree and step.actions:
                options = [self._movement(step.actions, game, view, query.steps[i + 1 :])]
            else:
                options = [self._actions(a, game, view) for a in step.actions]
            anyone = lambda t: Take(kind=t.kind, by="either") if t.by == "neither" else t
            moves, during = len(options), [(t, self._taken(anyone(t), game, view)) for t in step.meanwhile]
            if not step.actions and not step.taken:
                options = [self._moments(step, game, view, true, allowed if chains is None else None)]
            options += [self._taken(t, game, view) for t in step.taken if t.by != "neither"]
            nobody = [self._taken(anyone(t), game, view) for t in step.taken if t.by == "neither"]
            quiet = [f"Nobody {TAKES[t.kind]} within {within}s" for t in step.taken if t.by == "neither"]
            best: dict[int, _Chain] = {}
            for before in [None] if chains is None else chains:
                for events in _together(options, before.end if before else None, within):
                    if self._tree and before and step.actions and not events[0].sure:
                        # Two consecutive unreadable movements cannot establish a transition.
                        if not before.clear:
                            continue
                    start = min(e.start for e in events) if events else before.end
                    if before is None and not allowed[start]:
                        continue
                    if true is not None and not true[start]:
                        continue
                    clear = not events or any(e.sure for e in events)
                    context = self._context(step, events[:moves], during, start, view)
                    if context is None:
                        continue
                    if not step.actions and not step.taken:
                        # The conditions are the step itself, told with the numbers they really had.
                        events, context = tuple(e._replace(context=False) for e in context), ()
                    limit = min((before.end if before else start) + within, last)
                    if any(start < e.start <= limit for taken in nobody for e in taken):
                        continue
                    events += tuple(Event(start, start, text) for text in quiet) + context
                    new = _Chain(
                        before.start if before else start, max(e.end for e in events),
                        (before.events if before else ()) + tuple(sorted(events)), clear,
                    )  # fmt: skip
                    if new.end not in best or new.rank > best[new.end].rank:
                        best[new.end] = new
            chains = list(best.values())
        return chains or []

    def _context(
        self, step: Step, moves: tuple[Event, ...], during: list[tuple[Take, list[Event]]], start: int, view: int
    ) -> tuple[Event, ...] | None:  # fmt: skip
        """What else was going on in this step, or None if something asked for wasn't."""
        out = []
        if during:
            slack = config.load()["ask"]["while_slack_s"]
            first, last = min(e.start for e in moves) - slack, max(e.end for e in moves) + slack
            # "Either" goes last, so it can't use up the one thing that a named team took.
            for take, events in sorted(during, key=lambda d: d[0].by == "either"):
                near = [e for e in events if first <= e.start <= last]
                inside = [e for e in near if e not in out]
                if take.by == "neither":
                    if near:  # also one that another part of this step asked for
                        return None
                    out.append(Event(start, start, f"Nobody {TAKES[take.kind]} meanwhile", context=True))
                elif not inside:
                    return None
                else:
                    out.append(inside[0])
        for p in step.present:
            vote, text = self._present(p, start, view)
            if vote == tree.NO:
                return None
            out.append(Event(start, start, text, vote == tree.YES, context=True))
        if step.state:
            out.append(Event(start, start, "With " + self._values(step.state, start, view), context=True))
        return tuple(out)

    def _present(self, p: Presence, row: int, view: int) -> tuple[int, str]:
        (vote,), (there,), (unseen,) = presence_votes(self.areas, p, slice(row, row + 1), view)
        whose = "us" if p.who == "us" else "them"
        if p.role is not None:
            named = _where(p)
            return vote, named[0].upper() + named[1:] + (" (position not known)" if vote == tree.UNKNOWN else "")
        return vote, f"{there} of {whose} {'is' if there == 1 else 'are'} {_place(p)}" + (f", {unseen} not seen" if unseen else "")

    def _moments(self, step: Step, game: dict, view: int, true: np.ndarray | None, allowed: np.ndarray | None) -> list[Event]:
        """A step with nothing but conditions: when they begin to hold, or any second they do after an earlier step.

        allowed is where a play may start, for the first step. One that already holds there begins there.
        """
        rows = slice(game["offset"], game["offset"] + game["duration_s"] + 1)
        votes = [presence_votes(self.areas, p, rows, view)[0] for p in step.present]
        if true is not None:
            votes.append(np.where(true[rows], tree.YES, tree.NO))
        vote = tree.combine(votes)
        if allowed is not None:
            vote = np.where(allowed[rows], vote, tree.NO)
            # Seconds without positions don't end a stretch, or each gap would start a new one.
            known = np.flatnonzero(vote != tree.UNKNOWN)
            before = np.concatenate([[tree.NO], vote[known][:-1]])
            at = known[(vote[known] == tree.YES) & (before != tree.YES)]
        else:
            at = np.flatnonzero(vote == tree.YES)
        text = " and ".join([_where(p) for p in step.present] + [_asked(c) for c in step.state])
        return [Event(row, row, text[0].upper() + text[1:]) for row in (rows.start + at).tolist()]

    def _movement(self, actions: list[Action], game: dict, view: int, later: list[Step]) -> list[Event]:
        """Conjoin the requested facts. A contradiction always rules the phase out.

        Giving ground is followed to the end of the fight, unless a later step says what the
        team does there next.
        """
        required = defaultdict(list)
        for a in actions:
            required[view if a.who == "us" else 1 - view, a.at].append(a.did)
        phases = {(side, at): self._phases.get((game["game_id"], side, at), {}) for side, at in required}
        told = {(view if a.who == "us" else 1 - view, a.at) for step in later for a in step.actions}
        told |= {(view if t.by == "us" else 1 - view, t.kind) for step in later for t in step.taken if t.by in ("us", "them")}
        ends = [key for key, names in required.items() if tree.RETREATS.intersection(names) and key not in told]
        width = config.load()["behaviour"]["phase_s"]
        out = []
        for second in next(iter(phases.values())):
            if not all(second in rows for rows in phases.values()):
                continue
            votes = [phases[key][second]["is_" + name] for key, names in required.items() for name in names]
            if tree.NO in votes:
                continue
            parts, returned = [], 0
            for (side, at), names in required.items():
                row = phases[side, at][second]
                who = "We" if side == view else "They"
                movement = " and ".join(f"{DID[name]} {_name(at)}" for name in names)
                if any(row["is_" + name] == tree.UNKNOWN for name in names):
                    movement = "possibly " + movement
                after = ""
                if (side, at) in ends:
                    fight = self._fight((game["game_id"], side, at), second)
                    after = AFTER[fight.stayed_away]
                    if fight.stayed_away == tree.NO:
                        returned = max(returned, game["offset"] + fight.end)
                parts.append(f"{who} {movement}{after} ({tree.evidence(row, names)})")
            start = game["offset"] + second
            out.append(Event(start, start + width, ". ".join(parts), tree.UNKNOWN not in votes, width, returned=returned))
        return out

    def _actions(self, a: Action, game: dict, view: int) -> list[Event]:
        """Each time that side did this at dragon, and each visit where we can't tell how it ended."""
        side, wanted = view if a.who == "us" else 1 - view, NAMES["tactic"].index(a.did)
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

    def _distinct(self, found: list[tuple[_Chain, int]], game: dict, query: Query) -> list[Play]:
        """Plays of one game that start close together are one moment, as in the other searches.

        So are giving ground, going back in, and giving ground for good later in the same fight.
        """
        near, kept = config.load()["search"]["merge_s"], []
        for chain, view in sorted(found, key=lambda f: (not f[0].sure, f[0].returned > 0, f[0].start, f[1])):
            if any(chain.start < other.start < chain.returned and view == seen for other, seen in kept):
                continue
            if all(abs(chain.start - other.start) >= near for other, _ in kept):
                kept.append((chain, view))
        first = game["offset"]
        out = []
        for chain, view in sorted(kept, key=lambda f: f[0].start):
            steps = [f"{clock(e.start - first)} · {e.text}" for e in chain.events]
            if query.steps and query.state:
                steps[0] += " · At start, " + self._values(query.state, chain.start, view)
            out.append(Play(game["game_id"], view, chain.start - first, chain.end - first, steps, chain.sure))
        return out

    def _values(self, conditions: list[Condition], row: int, view: int) -> str:
        """What each condition's number really was."""
        parts = []
        for c in conditions:
            side = view if c.who == "us" else 1 - view
            if c.measure == "gold_lead":
                value = int(self.states.gold[row]) * (1 if side == 0 else -1)
            elif c.measure == "alive_lead":
                value = int(self.states.alive[row, side]) - int(self.states.alive[row, 1 - side])
            else:
                value = int(getattr(self.states, sk.COUNTS[c.measure])[row, side])
            parts.append(f"{'our' if c.who == 'us' else 'their'} {MEASURES[c.measure]} {value}")
        return ", ".join(parts)


class _Row:
    """One phase of the tactics table, read by column. A dict for each of them would take far more memory."""

    __slots__ = ("column", "i")

    def __init__(self, column, i: int) -> None:
        self.column, self.i = column, i

    def __getitem__(self, name: str):
        return self.column(name)[self.i]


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
