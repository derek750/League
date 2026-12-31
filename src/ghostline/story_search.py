"""Find the plays a story describes, by following each game forward.

No clip is judged alone. Facts say where a play can be: who took what, and the state of the game.
The steps are then lined up along the game, each up to within_s after the one before, wherever
they fit best together. Drawings only decide the order of the results.
"""

from dataclasses import dataclass, fields
from functools import cached_property

import numpy as np
import polars as pl

from ghostline import config, damage, gamestate, situation, story_rank
from ghostline.geometry import mirror_uv
from ghostline.plays import PLAYER, _situation
from ghostline.roles import ROLES
from ghostline.search import clock
from ghostline.story import PITS, PLACED, PLACES, TAKES, Crowd, Fighting, Point, Step, Story, Take, describe, near_words, nearest, only_nobody, sketches, tidy, where_words
from ghostline.story_rank import STEP
from ghostline.windows import MISSING, Timeline, folder

NEVER = np.iinfo(np.int64).max // 4  # a row no game reaches
WHO = {"us": "We", "them": "They"}


def best_ahead(values: np.ndarray, reach: int) -> tuple[np.ndarray, np.ndarray]:
    """For each place, the largest of it and the next `reach` values, and where that is. The first wins a tie.

    Windows are doubled until two of them, overlapping, cover the whole reach.
    """
    best, at, size = values.copy(), np.arange(len(values)), 1

    def join(shift: int) -> None:
        later = np.flatnonzero(best[shift:] > best[:-shift]) if 0 < shift < len(best) else np.zeros(0, np.int64)
        best[later], at[later] = best[later + shift], at[later + shift]

    while size * 2 <= reach + 1:
        join(size)
        size *= 2
    join(reach + 1 - size)
    return best, at


@dataclass(frozen=True)
class Found:
    """One play, in game seconds."""

    game: str
    view: int  # 0 if blue is "us", 1 if red is
    start: int
    end: int
    score: float | None  # 0 to 1, higher fits better. None if the story has nothing to rank by
    steps: list[str]  # "21:14 · Both teams close to dragon"
    seen: float  # share of player-time with a known position


@dataclass
class _Part:
    """One step over every second of every game, from one side. Rows are the second it starts."""

    step: Step
    score: np.ndarray  # what it adds, or -inf where it can't start
    end: np.ndarray  # when it is over
    after: np.ndarray  # the first second the next step may start
    reach: int  # and how many seconds after that it still may
    drawn: np.ndarray | None = None  # how well the drawing fits
    total: np.ndarray | None = None  # the best this step and all later ones can add up to
    then: np.ndarray | None = None  # where the next step starts, in that best play


LANES, TOWERS = ("top", "mid", "bot"), {1: "outer", 2: "inner", 3: "inhibitor"}
BUILDINGS = {f"{side}-turret-{lane}-{i}": f"{place} {lane} tower" for side in ("blue", "red") for lane in LANES for i, place in TOWERS.items()}
BUILDINGS |= {f"{side}-inhibitor-{lane}": f"{lane} inhibitor" for side in ("blue", "red") for lane in LANES}
BUILDINGS |= {f"{side}-turret-base-{i}": "nexus tower" for side in ("blue", "red") for i in (1, 2)}


class Stories:
    """Every game on this computer."""

    def __init__(
        self, timeline: Timeline, states: gamestate.Situations, games: pl.DataFrame,
        alive: np.ndarray | None = None, places: pl.DataFrame | None = None, hurt: damage.Hurt | None = None,
    ) -> None:  # fmt: skip
        """places is where kills and buildings fell: row, kind, side that did it, u and v.

        alive is who is alive, [rows, 10], also while nobody is seen. hurt is the damage players took from each other, from `ghostline damage`.
        """
        self.timeline, self.states, self.places, self.hurt = timeline, states, places, hurt
        self.alive = timeline.alive if alive is None else alive
        self.games = games.sort("offset")
        self.offsets = self.games["offset"].to_numpy()
        gained = np.diff(states.taken, axis=0, prepend=states.taken[:1] * 0)
        self.takes = {
            (kind, side): np.repeat(np.flatnonzero(gained[:, i, side]), gained[gained[:, i, side] > 0, i, side])
            for i, kind in enumerate(gamestate.TAKEN) for side in (0, 1)
        }  # fmt: skip
        self.taken = {(kind, side): states.taken[:, i, side] for i, kind in enumerate(gamestate.TAKEN) for side in (0, 1)}
        for side in (0, 1):
            plates = places.filter(pl.col("kind") == "plate", pl.col("side") == side)["row"].to_numpy() if places is not None else np.zeros(0, np.int64)
            self.takes["plate", side] = np.sort(plates)
            self.taken["plate", side] = np.cumsum(np.bincount(plates, minlength=len(states.second)))
        for side in (0, 1):  # Elder is counted with the dragons, so pick it out
            rows = self.takes["dragon", side]
            rows = rows[states.elders[rows, side] > np.where(states.second[rows] > 0, states.elders[rows - 1, side], 0)]
            self.takes["elder", side] = rows
            self.taken["elder", side] = np.cumsum(np.bincount(rows, minlength=len(states.second)))

    @cached_property
    def where(self) -> np.ndarray:
        """[steps, 10, 2] where everyone was every STEP seconds, on a line between two sightings."""
        return damage.places(self.timeline, self.states.alive[:, 0] != gamestate.UNKNOWN)[0]

    def find(self, story: Story, ranker, k: int | None = None, split: str | tuple[str, ...] | None = None, *, exclude_game: str | None = None, view: int | None = None) -> list[Found]:
        """The plays with the right facts, best fit first. k stops early. split keeps to those games, by one name or several."""
        if view not in (None, 0, 1):
            raise ValueError("Choose blue, red, or either team.")
        steps, nobody = [], []
        for step in tidy(story):
            if only_nobody(step):
                nobody[-1] += step.taken
            else:
                steps.append(step)
                nobody.append([])
        if any(t.near for s in steps for t in s.taken) and self.places is None:
            raise ValueError("Where kills happened isn't here. Run ghostline clean.")
        if any(s.fighting for s in steps) and self.hurt is None:
            raise ValueError("How much players hurt each other hasn't been worked out here yet. Run ghostline damage.")
        games = self._games(steps, split)
        if exclude_game is not None:
            games = games[self.games["game_id"].to_numpy()[games] != exclude_game]
        return _Search(self, games).find(steps, nobody, story, ranker, k, view) if len(games) else []

    def _games(self, steps: list[Step], split: str | tuple[str, ...] | None) -> np.ndarray:
        """The games asked for in which everything needed was taken by someone. The rest can't match."""
        keep = np.ones(len(self.offsets), bool)
        if split is not None:
            keep &= self.games["split"].is_in([split] if isinstance(split, str) else list(split)).to_numpy()
        for t in (t for s in steps for t in s.taken if t.needed and t.by != "neither"):
            rows = np.concatenate([self.takes[t.kind, side] for side in (0, 1)])
            keep &= np.bincount(np.searchsorted(self.offsets, rows, "right") - 1, minlength=len(keep)) >= t.count
        return np.flatnonzero(keep)


class _Search:
    """One search, over some of the games laid end to end. Rows here are its own, and `source` has the original ones."""

    def __init__(self, stories: Stories, games: np.ndarray) -> None:
        full = stories.states
        ends = np.append(stories.offsets[1:], len(full.last))
        self.lengths, self.stories, self.kept = (ends - stories.offsets)[games], stories, games
        self.offsets = np.concatenate([[0], np.cumsum(self.lengths)[:-1]])
        shift = np.repeat(stories.offsets[games] - self.offsets, self.lengths)
        self.rows = np.arange(len(shift))
        self.shift, self.source = shift, self.rows + shift
        cut = {f.name: getattr(full, f.name)[self.source] for f in fields(full) if f.name not in ("taken", "last")}
        self.states = gamestate.Situations(**cut, taken=full.taken, last=full.last[self.source] - shift)
        self.offset = self.rows - self.states.second  # the first row of each row's game
        self.inside = self.states.alive[:, 0] != gamestate.UNKNOWN
        self.counted = {}  # crowds already counted, as every result asks again
        self.takes = {key: self._here(rows)[0] for key, rows in stories.takes.items()}

    def _here(self, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Original rows as rows of this search, and which of them are in it."""
        game = np.searchsorted(self.stories.offsets, rows, "right") - 1
        at = np.full(len(self.stories.offsets), -1)
        at[self.kept] = np.arange(len(self.kept))
        inside = at[game] >= 0
        place = at[game[inside]]
        return rows[inside] - self.stories.offsets[game[inside]] + self.offsets[place], inside

    def find(self, steps: list[Step], nobody: list[list[Take]], story: Story, ranker, k: int | None, only_view: int | None = None) -> list[Found]:
        allowed = self.inside & self._minutes(story)
        views = [self._parts(steps, nobody, allowed, ranker, view) for view in (0, 1)]
        return self._distinct(views, k, only_view)

    def _minutes(self, story: Story) -> np.ndarray:
        second, keep = self.states.second, np.ones(len(self.rows), bool)
        if story.from_minute is not None:
            keep &= second >= story.from_minute * 60
        if story.to_minute is not None:
            keep &= second <= story.to_minute * 60
        return keep

    def _parts(self, steps: list[Step], nobody: list[list[Take]], allowed: np.ndarray, ranker, view: int) -> list[_Part]:
        parts = [self._part(step, after, view) for step, after in zip(steps, nobody)]
        first = parts[0]
        first.score[~allowed] = -np.inf
        if not any(s.drawings or s.taken or s.crowd for s in steps):
            # Nothing happens, so a play is where the situation begins. One that already held counts from the
            # first second asked for.
            holds = np.isfinite(first.score)
            first.score[~(holds & ~np.concatenate([[False], holds[:-1]]))] = -np.inf
        # Work out where the facts allow each step before comparing any drawing, which is the slow part.
        self._line_up(parts)
        possible = self._possible(parts)
        for part, rows in zip(parts, possible):
            if part.step.drawings:
                part.drawn = np.zeros(len(self.rows), np.float32)
                part.drawn[rows] = ranker.fit(sketches(part.step), self.source[rows], view)
                part.score += part.drawn
        self._line_up(parts)
        return parts

    def _part(self, step: Step, nobody: list[Take], view: int) -> _Part:
        """Where the facts of one step allow it to start, and what else about it fits."""
        c, last = config.load()["story"], self.states.last
        length, slack = step.seconds if step.drawings else 0, c["slack_s"] if step.drawings else 0
        needed = [t for t in step.taken if t.needed and t.by != "neither"]
        ok = situation.fits(self.states, _situation(step.state), view)
        for t in step.timers:
            ok &= self._timer(t)
        if needed and not step.drawings:  # it starts with something taken, so look at the second before
            ok = ok[np.maximum(self.rows - 1, self.offset)]
        ok = ok & self.inside
        if step.drawings:
            ok &= (self.states.second % STEP == 0) & (self.rows + length <= last)
            end, after = self.rows + length, self.rows + (length + 1) // 2  # the next step may already be under way
            if needed:
                done = self._finish(needed, np.maximum(self.rows - slack, self.offset), ok, view)
                ok &= done <= end + slack
                end, after = np.maximum(end, np.where(ok, done, 0)), np.maximum(after, np.where(ok, done, 0) + 1)
        elif needed:
            begins = np.zeros(len(ok), bool)
            for t in needed:
                for side in self._sides(t.by, view):
                    begins[self.takes[t.kind, side]] = True
            ok &= begins
            end = self._finish(needed, self.rows, ok, view)
            ok &= end <= self.rows + c["within_s"]
            end = np.where(ok, end, self.rows)
            after = end + 1  # one event never counts for two steps
        else:
            end = after = self.rows
            if step.crowd:
                ok &= self.states.second % STEP == 0
        end = np.minimum(end, np.maximum(last, self.rows))
        for t in step.taken:
            if t.by == "neither":
                until = np.minimum(end + (slack if step.drawings else c["within_s"]), last)
                ok &= self._count(t, self.rows - slack - 1, until, view) == 0
        for t in nobody:
            ok &= self._count(t, end, np.minimum(end + c["within_s"], last), view) == 0
        score = np.zeros(len(ok), np.float32)
        for t in step.taken:
            if t.near:
                score += self._nearness(t, self.rows - slack, end + slack, view)
            elif not t.needed and t.by != "neither":
                score += self._count(t, self.rows - slack - 1, np.minimum(end + slack, last), view) >= t.count
        for crowd in step.crowd:
            at = np.flatnonzero(ok)
            off = np.abs(self._crowd(crowd, step, view, at, end[at]) - crowd.number)
            if crowd.where == "alive":  # also at the end: someone caught who is back again is no longer missing
                off = np.maximum(off, np.abs(self.counted[self._key(crowd, view)][self.source[end[at]] // damage.STEP] - crowd.number))
            score[at] += (1 / (1 + off)).astype(np.float32)
        for f in step.fighting:
            at, half = np.flatnonzero(ok), c["fight_half"]
            hurt = self._hurt(f, step, at, end[at], view)
            score[at] += ((hurt if f.amount == "a lot" else half) / (hurt + half)).astype(np.float32)
        score[~ok] = -np.inf
        return _Part(step, score, end, np.minimum(after, len(ok) - 1), c["within_s"] + (length // 2 if step.drawings else 0))

    def _timer(self, t) -> np.ndarray:
        i = gamestate.MONSTERS.index(t.monster)
        status, wait = self.states.status[:, i], self.states.timer[:, i]
        ok = (status == gamestate.UPCOMING) & (wait >= max(t.low, 1)) & (wait <= t.high)
        return ok | (status == gamestate.ALIVE) if t.low == 0 else ok

    def _sides(self, by: str, view: int) -> tuple[int, ...]:
        return {"us": (view,), "them": (1 - view,)}.get(by, (0, 1))

    def _finish(self, takes: list[Take], first: np.ndarray, where: np.ndarray, view: int) -> np.ndarray:
        """The second by which everything asked for has been taken, counting from `first`. Nothing counts twice."""
        where = np.flatnonzero(where)
        first, out = first[where], np.full(len(self.rows), NEVER)
        done = first.astype(np.int64)
        for kind in {t.kind for t in takes}:
            want = {by: sum(t.count for t in takes if t.kind == kind and t.by == by) for by in ("us", "them", "either")}
            for by in ("us", "them", "either"):
                count = sum(want.values()) if by == "either" else want[by]
                if not want[by]:
                    continue
                rows = np.sort(np.concatenate([self.takes[kind, side] for side in self._sides(by, view)]))
                at = np.searchsorted(rows, first, "left") + count - 1
                done = np.maximum(done, np.append(rows, NEVER)[np.minimum(at, len(rows))])
        out[where] = np.where(done <= self.states.last[where], done, NEVER)
        return out

    def _count(self, t: Take, before: np.ndarray, until: np.ndarray, view: int) -> np.ndarray:
        """How many of these were taken after `before`, up to and including `until`, in the same game."""
        before = np.maximum(before, self.offset - 1)
        out = np.zeros(len(self.rows), np.int32)
        for side in self._sides(t.by, view):
            total = self.stories.taken[t.kind, side]  # counted over the original rows
            since = before + self.shift
            out += total[np.minimum(until, len(self.rows) - 1) + self.shift] - np.where(since >= 0, total[np.maximum(since, 0)], 0)
        return out

    def _nearness(self, t: Take, first: np.ndarray, until: np.ndarray, view: int) -> np.ndarray:
        """1 if one of these happened right where the coach put it, down to 0 at near_reach."""
        u, v = _spot(t.near, view)
        there = self.stories.places.filter(pl.col("kind") == t.kind, pl.col("side").is_in(self._sides(t.by, view))).sort("row")
        rows, inside = self._here(there["row"].to_numpy())
        there = there.filter(inside)
        away = np.nan_to_num(np.hypot(there["u"].to_numpy() - u, there["v"].to_numpy() - v), nan=np.inf)
        worth = np.append(np.clip(1 - away / config.load()["story"]["near_reach"], 0, 1), 0).astype(np.float32)
        a = np.searchsorted(rows, np.maximum(first, self.offset), "left")
        b = np.searchsorted(rows, np.minimum(until, self.states.last), "right")
        best = np.maximum.reduceat(worth, np.stack([a, np.maximum(b, a)], 1).ravel())[::2]
        return np.where(b > a, best, 0)

    def _hurt(self, f: Fighting, step: Step, at: np.ndarray, end: np.ndarray, view: int) -> np.ndarray:
        """Damage the teams took from each other near a place, during a step from `at` to `end`.

        Around something taken without a drawing it looks further, as the fighting often comes first.
        """
        c = config.load()["story"]
        before, late = (c["slack_s"], c["slack_s"]) if step.drawings else (c["fight_before_s"], c["fight_after_s"])
        first, until = np.maximum(at - before, self.offset[at]), np.minimum(end + late, self.states.last[at])
        total = self.stories.hurt.around(*_spot(f.near, view), c["fight_reach"])
        return total[self.source[until] // damage.STEP + 1] - total[self.source[first] // damage.STEP]

    def _crowd(self, c: Crowd, step: Step, view: int, at: np.ndarray, end: np.ndarray) -> np.ndarray:
        """How many of a team were there on average during a step from `at` to `end`, or the fewest alive at once.

        For something taken without a drawing, who is alive is read from as long before it as a step may wait. A fight
        between two steps then counts, even if everyone is back.
        """
        key = self._key(c, view)
        if key not in self.counted:  # every result asks again
            count = self._count_crowd(c, view)
            self.counted[key] = count if c.where == "alive" else np.concatenate([[0.0], np.cumsum(count, dtype=np.float64)])
        known, until = self.counted[key], self.source[end] // damage.STEP + 1
        if c.where == "alive":
            before = 0 if step.drawings else config.load()["story"]["within_s"]
            first = self.source[np.maximum(at - before, self.offset[at])] // damage.STEP
            return np.minimum.reduceat(np.append(known, 5), np.stack([first, until], 1).ravel())[::2] if len(at) else np.zeros(0)
        first = self.source[at] // damage.STEP
        return (known[until] - known[first]) / (until - first)

    @staticmethod
    def _key(c: Crowd, view: int) -> tuple[str, int]:
        return c.model_dump_json(exclude={"number"}), view

    def _count_crowd(self, c: Crowd, view: int) -> np.ndarray:
        """The same at each step of STEP seconds, over the original rows. Someone further away counts for less, without an edge."""
        side = view if c.who == "us" else 1 - view
        slots = slice(5 * side, 5 * side + 5) if c.role is None else [5 * side + ROLES.index(c.role)]
        alive = self.stories.alive[:: damage.STEP, slots].astype(np.float32)
        if c.where == "alive":
            return alive.sum(1)
        there, reach = self.stories.where[:, slots], config.load()["story"]["crowd_reach"]
        close = lambda spot: 1 / (1 + (np.linalg.norm(there - spot, axis=-1) / reach) ** 4) * alive  # noqa: E731
        if c.where == "near":
            return close(np.array(_spot(c.near, view), np.float32)).sum(1)
        return np.max([close(there[:, [i]]).sum(1) * alive[:, i] for i in range(5)], axis=0)  # around whoever has most with them

    def _line_up(self, parts: list[_Part]) -> None:
        """From the last step to the first: the best play that starts at each second with each step."""
        ahead = None
        for part in reversed(parts):
            part.total = part.score
            if ahead is not None:
                value, at = self._best_within(ahead, part.reach)
                part.then = at[part.after]
                same = self.states.last[part.then] == self.states.last
                part.total = np.where(same, part.score + value[part.after], -np.inf).astype(np.float32)
            ahead = part.total

    def _best_within(self, total: np.ndarray, reach: int) -> tuple[np.ndarray, np.ndarray]:
        """For each second, the best of it and the next `reach`, and where that is.

        Games are pad_s apart. The first seconds of a game are out of reach of a play that
        started in it, so they are hidden from the game before.
        """
        total = np.where(self.states.second < reach - config.load()["windows"]["pad_s"] + 1, -np.inf, total)
        return best_ahead(total, reach)

    def _possible(self, parts: list[_Part]) -> list[np.ndarray]:
        """The rows at which each step can be part of a whole play."""
        reached, out = np.isfinite(parts[0].total), []
        for i, part in enumerate(parts):
            rows = np.flatnonzero(reached & np.isfinite(part.total))
            out.append(rows)
            if i + 1 < len(parts):
                edges = np.zeros(len(self.rows) + 1, np.int64)
                np.add.at(edges, part.after[rows], 1)
                np.add.at(edges, np.minimum(part.after[rows] + part.reach + 1, len(self.rows)), -1)
                reached = np.cumsum(edges[:-1]) > 0
        return out

    def _distinct(self, views: list[list[_Part]], k: int | None, only_view: int | None = None) -> list[Found]:
        """One result for each moment: the best start, of plays in one game that overlap or start close together."""
        near, asked = config.load()["search"]["merge_s"], self._asked(views[0])
        starts, sides, ends, totals = [], [], [], []
        for view, parts in enumerate(views):
            if only_view is not None and view != only_view:
                continue
            rows = np.flatnonzero(np.isfinite(parts[0].total))
            end, at = parts[0].end[rows], rows
            for before, part in zip(parts, parts[1:]):
                at = before.then[at]
                end = np.maximum(end, part.end[at])
            starts, sides = [*starts, rows], [*sides, np.full(len(rows), view)]
            ends, totals = [*ends, end], [*totals, parts[0].total[rows]]
        start, side, end, total = (np.concatenate(x) for x in (starts, sides, ends, totals))
        # Best first, then newer games, then the start closest to what happened.
        order = np.lexsort((-start, self.states.newest[start], -np.round(total, 4)))
        kept, out = {}, []
        for i in order.tolist():
            a, b = int(start[i]), int(end[i])
            game = int(np.searchsorted(self.offsets, a, "right")) - 1
            others = kept.setdefault(game, [])
            if any(a <= d and c <= b or abs(a - c) < near for c, d in others):
                continue
            others.append((a, b))
            out.append(self._told(views[side[i]], int(side[i]), game, a, b, total[i] / asked if asked else None))
            if len(out) == k:
                break
        return out

    @staticmethod
    def _asked(parts: list[_Part]) -> int:
        """How many things a play is ranked by. Each counts the same."""
        steps = [p.step for p in parts]
        soft = lambda t: t.near is not None or (not t.needed and t.by != "neither")  # noqa: E731
        return sum(bool(s.drawings) + sum(map(soft, s.taken)) + len(s.fighting) + len(s.crowd) for s in steps)

    def _told(self, parts: list[_Part], view: int, game: int, start: int, end: int, score: float | None) -> Found:
        """The play as a story, with the numbers it really had."""
        first, lines, at = int(self.offsets[game]), [], start
        top = config.load()["story"]["top_share"]
        for i, part in enumerate(parts):
            step, until = part.step, int(part.end[at])
            if step.drawings or not step.taken:
                text = step.says
                if part.drawn is not None:
                    text += f" (closer to the drawing than {1 - top ** float(part.drawn[at]):.1%} of moments)"
                lines.append((at, text))
            slack = config.load()["story"]["slack_s"] if step.drawings else 0
            for t in {(t.kind, side) for t in step.taken if t.by != "neither" for side in self._sides(t.by, view)}:
                rows = self.takes[t]
                for row in rows[(rows >= max(at - slack, first)) & (rows <= until + slack)].tolist():
                    lines.append((row, f"{WHO['us' if t[1] == view else 'them']} {TAKES[t[0]]}"))
            for c in step.crowd:
                (number,) = self._crowd(c, step, view, np.array([at]), np.array([until]))
                who = f"At least {number:.0f} of {c.who}" if c.where == "alive" and c.role is None else f"{number:.1f} of {c.who}" if c.role is None else f"{number:.0%} of the time, {'our' if c.who == 'us' else 'their'} {PLAYER[c.role]}"
                lines.append((at, f"{who} {where_words(c)}"))
            for f in step.fighting:
                (hurt,) = self._hurt(f, step, np.array([at]), np.array([until]), view)
                lines.append((at, f"About {hurt:,.0f} damage taken from each other {near_words(f.near)} (estimated)"))
            if i + 1 < len(parts):
                at = int(part.then[at])
        within = lambda rows: int(((rows >= start) & (rows <= end)).sum())  # noqa: E731
        lost = [within(self.takes["kill", 1 - view]), within(self.takes["kill", view])]
        told = [f"{clock(row - first)} · {text}" for row, text in sorted(set(lines), key=lambda x: x[0])]
        told.append(f"In all we lost {lost[0]} and they lost {lost[1]}")
        seen = float((self.stories.timeline.state[self.source[start] : self.source[end] + 1] != MISSING).mean())
        return Found(self.stories.games["game_id"][int(self.kept[game])], view, start - first, end - first, None if score is None else float(score), told, seen)


def load_places(n: int | str | None, games: pl.DataFrame) -> pl.DataFrame | None:
    """Where kills and buildings fell, as (row, kind, side that did it, u, v, name). A name is like "outer bot tower"."""
    clean = folder(n, "clean")
    if not (clean / "events.parquet").exists():
        return None
    people = pl.scan_parquet(clean / "participants.parquet").select("game_id", target_id="player_id", lost="side")
    # A building's id starts with the side that loses it.
    lost = pl.when(pl.col("kind") == "kill").then("lost").otherwise(pl.col("target_id").str.split("-").list.first())
    return (
        pl.scan_parquet(clean / "events.parquet").filter(pl.col("kind").is_in(PLACED), (pl.col("u").is_not_null() | (pl.col("kind") == "plate")))
        .join(games.lazy().select("game_id", "offset", "duration_s"), on="game_id")
        .filter(pl.col("clock_s").is_between(0, pl.col("duration_s")))
        .join(people, on=["game_id", "target_id"], how="left")
        .select("kind", "u", "v", name=pl.col("target_id").replace_strict(BUILDINGS, default=""), row=pl.col("offset") + pl.col("clock_s"), side=(lost == "blue").cast(pl.Int64))
        .drop_nulls(subset=["kind", "row", "side"]).sort("row").collect()
    )  # fmt: skip


def _spot(p: Point, view: int) -> tuple[float, float]:
    """Where a point of a story is on the real map. The pits are in one place, whichever side we have."""
    if (name := nearest(p)) in PITS:
        return PLACES[name]
    return mirror_uv(p.u, p.v) if view else (p.u, p.v)


def load(n: int | str | None) -> Stories:
    data = folder(n, "windows")
    if not (data / "situations.npz").exists():
        raise SystemExit("Run `ghostline windows` first.")
    games = pl.read_parquet(data / "games.parquet")
    timeline = Timeline.load(data)
    return Stories(timeline, gamestate.Situations.load(data), games, gamestate.living(folder(n, "clean"), games, len(timeline.state)), load_places(n, games), damage.load(n))


def ranker(n: int | str | None, stories: Stories, name: str | None = None):
    """The way of comparing drawings that is named, or the one in the settings."""
    name = name or config.load()["story"]["rank_by"]
    if name == "embeddings":
        return story_rank.Embeddings(story_rank.Vectors(n, stories.timeline, stories.states), stories.states)
    if name == "distances":
        return story_rank.Distances(stories.timeline, stories.states, stories.alive)
    if name == "shuffled":
        return story_rank.Shuffled(config.load()["seed"])
    raise ValueError("[story].rank_by must be embeddings, distances or shuffled")


def run(story: Story, k: int, n: int | None, name: str | None = None, split: str | None = None) -> None:
    try:
        stories = load(n)
        found = stories.find(story, ranker(n, stories, name), k, split)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print(f"Understood as: {describe(story)}")
    if story.ignored:
        print(f"Not searched: {', '.join(story.ignored)}")
    info = {g["game_id"]: g for g in stories.games.iter_rows(named=True)}
    print(f"\nBest {len(found)}" if found else "\nNothing fits. Try asking for less.")
    for rank, p in enumerate(found, 1):
        g = info[p.game]
        us, them = (g["red_team"], g["blue_team"]) if p.view else (g["blue_team"], g["red_team"])
        fit = "" if p.score is None else f" · fit {p.score:.0%}"
        print(f"#{rank}  {us} v {them} · {g['event']}, game {g['game_number']} · {g['scheduled_start'][:10]}{fit} · {p.seen:.0%} of positions known")
        print("\n".join(f"      {step}" for step in p.steps))
