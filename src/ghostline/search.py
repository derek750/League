"""The simple search: compare a sketch with every second of every game. Nothing is learned."""

import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl
import torch
from torch.nn.functional import max_pool1d

from ghostline import config, gamestate, situation, sketch as sk
from ghostline.distance import DISTANCES
from ghostline.geometry import mirror_uv
from ghostline.windows import Timeline, folder

FAR = 9.0  # stands in for "somewhere else", always further than d_max


def device() -> torch.device:
    return torch.device("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")


@dataclass
class Hit:
    window: int  # row in the windows table
    view: int  # 0 if blue plays the sketch's "us", 1 if red does
    score: float
    start: int = 0  # timeline row where the matched play starts
    seconds: int = 0  # how long it lasts, at the speed that matched best


@dataclass
class Match:
    """For every window from each side's view, all shaped [2, windows]."""

    cost: np.ndarray  # lower is better, infinite where the situation rules the window out
    start: np.ndarray  # timeline row where the best play starts
    seconds: np.ndarray  # and how long it lasts


class Index:
    """The windows table, with the filters and merging both searches share."""

    def __init__(self, windows: pl.DataFrame) -> None:
        self.table = windows
        self.row = windows["row"].to_numpy()
        self.start = windows["start_s"].to_numpy()
        self.game = windows["game_id"].cast(pl.Categorical).to_physical().to_numpy()

    def allowed(self, s: sk.Sketch, only: np.ndarray | None = None) -> np.ndarray:
        keep = np.ones(len(self.row), bool) if only is None else only.copy()
        if s.clock and (s.players or not s.asks_about_the_game):  # else it limits the play's start
            keep &= (self.start >= s.clock[0]) & (self.start <= s.clock[1])
        if s.contains:
            keep &= self.table["contains"].list.set_intersection(s.contains).list.len().to_numpy() > 0
        return keep

    def distinct(self, costs: np.ndarray, keep: np.ndarray, k: int, match: Match | None = None) -> list[Hit]:
        """The k best moments. Overlapping windows of one moment count once."""
        near = config.load()["search"]["merge_s"]
        flat = np.where(keep, costs, np.inf).ravel()  # view 0 for every window, then view 1
        n, depth = costs.shape[1], min(len(flat), 100 * k)
        while True:
            best = np.argpartition(flat, depth - 1)[:depth] if depth < len(flat) else np.arange(len(flat))
            hits, taken = [], {}
            for i in best[np.argsort(flat[best], kind="stable")]:
                if len(hits) == k or not np.isfinite(flat[i]):
                    break
                w = int(i % n)
                starts = taken.setdefault(self.game[w], [])
                if all(abs(self.start[w] - t) >= near for t in starts):
                    starts.append(self.start[w])
                    view = int(i // n)
                    at = (int(match.start[view, w]), int(match.seconds[view, w])) if match else (int(self.row[w]), 0)
                    hits.append(Hit(w, view, float(flat[i]), *at))
            if len(hits) == k or depth == len(flat):
                return hits
            depth = min(len(flat), depth * 8)


class Baseline:
    """D = sum of w_k * min(d_k, d_max) + missing_cost * (share of points nobody was seen at).

    A sketch may also ask for a situation, which needs the game states. The situation is read
    at the second the play starts, and checked before the best start is chosen.
    """

    def __init__(self, timeline: Timeline, index: Index, states: gamestate.Situations | None = None) -> None:
        self.s, self.device = config.load()["search"], device()
        self.states = states
        self.distance = DISTANCES[self.s["distance"]]
        uv = torch.from_numpy(timeline.uv.astype(np.float32))
        uv[torch.from_numpy(~timeline.alive)] = FAR  # a dead player is not where the sketch wants one
        self.uv = uv.permute(1, 0, 2).to(self.device)  # [slot, row, 2]
        self.missing = torch.from_numpy(sk.is_missing(timeline)).T.to(self.device)
        self.row = torch.from_numpy(index.row.astype(np.int64)).to(self.device)

    def point_cost(self, slot: int, spot: tuple[float, float]) -> torch.Tensor:
        """Cost of expecting this player at this spot, for every second of every game."""
        d = self.distance(self.uv[slot], spot).clamp(max=self.s["d_max"])
        d = d.masked_fill(self.missing[slot], torch.inf)
        slack = self.s["time_slack_s"]
        d = -max_pool1d(-d[None, None], 2 * slack + 1, stride=1, padding=slack)[0, 0]
        return d.masked_fill(torch.isinf(d), self.s["missing_cost"])

    def costs(self, s: sk.Sketch) -> np.ndarray:
        """Cost of every window from each side's view, shaped [2, windows]. Lower is better."""
        return self.match(s).cost

    def match(self, s: sk.Sketch, points: list[dict] | None = None) -> Match:
        """Costs, and where in each window the best play starts.

        points is what point_costs(s) gave, to share between searches of one drawing.
        """
        if s.asks_about_the_game and self.states is None:
            raise SystemExit("This sketch asks about the situation. Run `ghostline windows` to work it out first.")
        if s.players:
            points = points or self.point_costs(s)
            views = [self._view(s, view, points[view]) for view in (0, 1)]
        else:
            views = [self._undrawn(s, view) for view in (0, 1)]
        return Match(*(torch.stack(part).cpu().numpy() for part in zip(*views)))

    def point_costs(self, s: sk.Sketch) -> list[dict]:
        """For each side's view, (player, point, role) -> cost per second. It ignores the situation."""
        out = []
        for view in (0, 1):
            points = {}
            for p, player in enumerate(s.players):
                for i, (_, u, v) in enumerate(player.points):
                    spot = mirror_uv(u, v) if view else (u, v)
                    for role in range(5) if player.role is None else [player.role]:
                        points[p, i, role] = self.point_cost(sk.slot(view, player.team, role), spot)
            out.append(points)
        return out

    def _view(self, s: sk.Sketch, view: int, points: dict) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        fits, closeness = self._asked(s, view)
        best = None
        for speed in self.s["speeds"]:
            play = self._play(s, points, speed)
            seconds = round(s.seconds * speed)
            if closeness is not None:
                play = self._blend(play, closeness)
            if s.state or s.outcomes:
                allowed = fits & self._to_device(situation.happened(self.states, s, view, seconds))
                play = play.masked_fill(~allowed, torch.inf)
            cost, start = self._per_window(play, s.seconds * speed)
            length = torch.full_like(start, seconds)
            if best is None:
                best = cost, start, length
            else:
                better = cost < best[0]
                best = tuple(torch.where(better, new, old) for new, old in zip((cost, start, length), best))
        return best

    def _asked(self, s: sk.Sketch, view: int) -> tuple[torch.Tensor | None, torch.Tensor | None]:
        """Which seconds the situation allows, and how close each is to what's preferred."""
        fits = self._to_device(situation.fits(self.states, s, view)) if s.state or s.outcomes else None
        closeness = self._to_device(situation.closeness(self.states, s, view)) if s.prefer else None
        return fits, closeness

    def _to_device(self, values: np.ndarray) -> torch.Tensor:
        return torch.from_numpy(values).to(self.device)

    def _blend(self, play: torch.Tensor, closeness: torch.Tensor) -> torch.Tensor:
        """1 - (movement share x movement similarity + the rest x situation similarity)."""
        share = config.load()["prefer"]["movement_weight"]
        movement = (1 - play / self.s["d_max"]).clamp(0, 1)
        return 1 - (share * movement + (1 - share) * closeness)

    def _undrawn(self, s: sk.Sketch, view: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Nothing drawn: the moments the situation begins to hold, newest games first.

        With preferences, closer moments come first and newer ones break ties.
        """
        states, seconds = self.states, round(s.seconds)
        allowed = situation.fits(states, s, view) & situation.happened(states, s, view, seconds)
        if s.clock:  # before looking for where a stretch begins, so one already running still counts
            allowed &= (states.second >= s.clock[0]) & (states.second <= s.clock[1])
        began = allowed.copy()
        began[1:] &= ~allowed[:-1]  # padding between games never fits, so no run crosses games
        closeness = situation.closeness(states, s, view) if s.prefer else None
        if s.prefer:  # a stretch can get closer to what's preferred part of the way through
            began[1:] |= allowed[1:] & (closeness[1:] != closeness[:-1])
        rows = np.arange(len(allowed))
        # Newer games get smaller numbers, and earlier moments of a game come first.
        order = states.newest.astype(np.float64) * len(rows) + rows
        if s.prefer:
            # Coarse steps of closeness, each bigger than any difference in date or time.
            order = order + np.round((1 - closeness.astype(np.float64)) * 1e4) * 1e10
        play = torch.from_numpy(np.where(began, order, np.inf))
        cost, start = self._per_window(play.to("cpu"), seconds, self.row.cpu())
        return cost, start, torch.full_like(start, seconds)

    def _play(self, s: sk.Sketch, points: dict, speed: float) -> torch.Tensor:
        """Cost of the play starting at each second, with the best role for every unlabelled player."""
        rows, total = self.uv.shape[1], 0
        for team in (0, 1):
            # Best way to give the first few players the set of roles in each mask.
            table = {0: torch.zeros(rows, device=self.device)}
            for p, player in enumerate(s.players):
                if player.team != team:
                    continue
                roles = range(5) if player.role is None else [player.role]
                reserved = sum(1 << q.role for q in s.players if q.team == team and q.role is not None)
                options = {}
                for role in roles:
                    if player.role is None and reserved >> role & 1:
                        continue
                    shifted = [self._later(points[p, i, role], round(t * speed)) for i, (t, _, _) in enumerate(player.points)]
                    options[role] = sum(shifted) / len(shifted)
                grown = {}
                for used, cost in table.items():
                    for role, extra in options.items():
                        if not used >> role & 1:
                            key, new = used | 1 << role, cost + extra
                            grown[key] = torch.minimum(grown[key], new) if key in grown else new
                table = grown
            total = total + torch.stack(list(table.values())).amin(0)
        return total / len(s.players)

    def _later(self, cost: torch.Tensor, seconds: int) -> torch.Tensor:
        if seconds == 0:
            return cost
        return torch.cat([cost[seconds:], cost.new_full((seconds,), self.s["missing_cost"])])

    def _per_window(self, play: torch.Tensor, seconds: float, at: torch.Tensor | None = None) -> tuple[torch.Tensor, torch.Tensor]:
        """Best start inside each window that still leaves room for the whole play, and which it was."""
        w, at = config.load()["windows"], self.row if at is None else at
        room = max(w["stride_s"], w["length_s"] - round(seconds))
        padded = torch.cat([play, play.new_full((room,), torch.inf)])
        best, start = max_pool1d(-padded[None, None], room + 1, stride=1, return_indices=True)
        return -best[0, 0][at], start[0, 0][at]


def clock(t: int) -> str:
    return f"{t // 60}:{t % 60:02d}"


def situation_line(states: gamestate.Situations, row: int, view: int, at: int) -> str:
    """One line on what was going on at this second, from the side playing "us"."""
    now = states.read(row)
    lead = None if now["gold"] is None else now["gold"] if view == 0 else -now["gold"]
    parts = [f"At {clock(at)}", "Gold unknown" if lead is None else f"Gold {lead / 1000:+.1f}k"]
    for pit in gamestate.MONSTERS:
        status, wait, name = now[pit], now[f"{pit}_in"], pit.capitalize()
        if pit != "dragon" and not (status == gamestate.ALIVE or 0 <= wait <= 60):
            continue  # Baron and Herald only when they are up or nearly so
        if status == gamestate.ALIVE:
            parts.append(f"{name} up")
        elif status == gamestate.UPCOMING and wait != gamestate.UNKNOWN:
            parts.append(f"{name} in {wait}s")
        else:
            parts.append(f"{name} timer unknown" if status == gamestate.UPCOMING else f"{name} unknown")
    for name, label in (("drakes", "Drakes"), ("alive", "Alive"), ("towers", "Towers lost")):
        ours, theirs = (now[name][side] for side in (view, 1 - view))
        parts.append(f"{label} {ours}-{theirs}" if gamestate.UNKNOWN not in (ours, theirs) else f"{label} unknown")
    for name, label in (
        ("inhibitors", "Inhibitors down"), ("barons", "Barons"), ("elders", "Elders"), ("heralds", "Heralds"),
        ("grubs", "Grubs"), ("atakhans", "Atakhan"),
    ):  # fmt: skip
        ours, theirs = (now[name][side] for side in (view, 1 - view))
        if max(ours, theirs) > 0:  # only once somebody has one
            parts.append(f"{label} {ours}-{theirs}")
    return " · ".join(parts)


TOOK = {
    "dragon": "took dragon", "baron": "took Baron", "herald": "took Herald", "grub": "took a grub",
    "atakhan": "took Atakhan", "tower": "destroyed a tower", "inhibitor": "destroyed an inhibitor",
}  # fmt: skip


def takes(states: gamestate.Situations, first: int, last: int, view: int, game_start: int) -> list[str]:
    """Objectives and structures taken after row `first`, up to and including `last`."""
    out = []
    for row in range(first + 1, min(last, int(states.last[first])) + 1):
        for i, kind in enumerate(gamestate.TAKEN):
            if kind == "kill":
                continue
            for who, side in (("We", view), ("They", 1 - view)):
                for _ in range(int(states.taken[row, i, side] - states.taken[row - 1, i, side])):
                    out.append(f"{clock(row - game_start)} · {who} {TOOK[kind]}")
    return out


def _who(index: Index, info: dict, h: Hit) -> tuple[dict, dict, int]:
    w = index.table.row(h.window, named=True)
    g = info[w["game_id"]]
    return w, g, w["row"] - w["start_s"]


def show(hits: list[Hit], index: Index, games: pl.DataFrame, drawn: bool = True) -> pl.DataFrame:
    """A readable table of hits."""
    info = {g["game_id"]: g for g in games.iter_rows(named=True)}
    rows = []
    for rank, h in enumerate(hits, 1):
        w, g, _ = _who(index, info, h)
        us, them = (g["blue_team"], g["red_team"]) if h.view == 0 else (g["red_team"], g["blue_team"])
        rows.append({
            "#": rank, "us": us, "them": them, "game": f"{g['event']}, game {g['game_number']}",
            "date": g["scheduled_start"][:10], "clock": f"{clock(w['start_s'])}-{clock(w['end_s'])}",
            "events": ", ".join(w["contains"]), "seen": f"{w['coverage']:.0%}",
            "score": round(h.score, 3) if drawn else None, "series": w["series_id"],
        })  # fmt: skip
    table = pl.DataFrame(rows)
    return table if drawn else table.drop("score", "seen", strict=False)


def describe(hits: list[Hit], index: Index, games: pl.DataFrame, states: gamestate.Situations) -> str:
    """For each hit, the situation when the matched play starts and what was taken after that."""
    info = {g["game_id"]: g for g in games.iter_rows(named=True)}
    lines = []
    for rank, h in enumerate(hits, 1):
        w, _, game_start = _who(index, info, h)
        lines.append(f"#{rank}  {situation_line(states, h.start, h.view, h.start - game_start)}")
        end = max(game_start + w["end_s"], h.start + h.seconds)
        lines += [f"      {line}" for line in takes(states, h.start, end, h.view, game_start)]
    return "\n".join(lines)


def run(path: Path, k: int, n: int | None) -> None:
    data = folder(n, "windows")
    timeline, index = Timeline.load(data), Index(pl.read_parquet(data / "windows.parquet"))
    states = gamestate.Situations.load(data) if (data / "situations.npz").exists() else None
    baseline, s = Baseline(timeline, index, states), sk.load(path)
    if baseline.device.type != "cpu":
        baseline.costs(s)  # warm up the GPU so the time below is what a coach would feel
    started = time.time()
    match = baseline.match(s)
    hits = index.distinct(match.cost, index.allowed(s), k, match)
    took = time.time() - started
    games = pl.read_parquet(data / "games.parquet")
    with pl.Config(tbl_rows=k, tbl_cols=20, tbl_width_chars=220, fmt_str_lengths=60, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True):  # fmt: skip
        print(f"{s.name}: best {len(hits)} moments in {took:.2f}s")
        if not hits:
            print("Nothing fits. Try asking for less.")
            return
        print(show(hits, index, games, bool(s.players)))
    if states is not None:
        print(describe(hits, index, games, states))
