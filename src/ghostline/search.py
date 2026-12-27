"""The simple search: compare a sketch with every second of every game. Nothing is learned."""

import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl
import torch
from torch.nn.functional import max_pool1d

from ghostline import config, sketch as sk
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


class Index:
    """The windows table, with the filters and merging both searches share."""

    def __init__(self, windows: pl.DataFrame) -> None:
        self.table = windows
        self.row = windows["row"].to_numpy()
        self.start = windows["start_s"].to_numpy()
        self.game = windows["game_id"].cast(pl.Categorical).to_physical().to_numpy()

    def allowed(self, s: sk.Sketch, only: np.ndarray | None = None) -> np.ndarray:
        keep = np.ones(len(self.row), bool) if only is None else only.copy()
        if s.clock:
            keep &= (self.start >= s.clock[0]) & (self.start <= s.clock[1])
        if s.contains:
            keep &= self.table["contains"].list.set_intersection(s.contains).list.len().to_numpy() > 0
        return keep

    def distinct(self, costs: np.ndarray, keep: np.ndarray, k: int) -> list[Hit]:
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
                    hits.append(Hit(w, int(i // n), float(flat[i])))
            if len(hits) == k or depth == len(flat):
                return hits
            depth = min(len(flat), depth * 8)


class Baseline:
    """D = sum of w_k * min(d_k, d_max) + missing_cost * (share of points nobody was seen at)."""

    def __init__(self, timeline: Timeline, index: Index) -> None:
        self.s, self.device = config.load()["search"], device()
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
        return torch.stack([self._view(s, view) for view in (0, 1)]).cpu().numpy()

    def _view(self, s: sk.Sketch, view: int) -> torch.Tensor:
        points = {}  # (player, point, role) -> cost per second
        for p, player in enumerate(s.players):
            for i, (_, u, v) in enumerate(player.points):
                spot = mirror_uv(u, v) if view else (u, v)
                for role in range(5) if player.role is None else [player.role]:
                    points[p, i, role] = self.point_cost(sk.slot(view, player.team, role), spot)
        best = None
        for speed in self.s["speeds"]:
            play = self._play(s, points, speed)
            best_here = self._per_window(play, s.seconds * speed)
            best = best_here if best is None else torch.minimum(best, best_here)
        return best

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

    def _per_window(self, play: torch.Tensor, seconds: float) -> torch.Tensor:
        """Best start inside each window that still leaves room for the whole play."""
        w = config.load()["windows"]
        room = max(w["stride_s"], w["length_s"] - round(seconds))
        padded = torch.cat([play, play.new_full((room,), torch.inf)])
        return -max_pool1d(-padded[None, None], room + 1, stride=1)[0, 0][self.row]


def show(hits: list[Hit], index: Index, games: pl.DataFrame) -> pl.DataFrame:
    """A readable table of hits."""
    clock = lambda t: f"{t // 60}:{t % 60:02d}"
    info = {g["game_id"]: g for g in games.iter_rows(named=True)}
    rows = []
    for rank, h in enumerate(hits, 1):
        w = index.table.row(h.window, named=True)
        g = info[w["game_id"]]
        us, them = (g["blue_team"], g["red_team"]) if h.view == 0 else (g["red_team"], g["blue_team"])
        rows.append({
            "#": rank, "us": us, "them": them, "game": f"{g['event']}, game {g['game_number']}",
            "date": g["scheduled_start"][:10], "clock": f"{clock(w['start_s'])}-{clock(w['end_s'])}",
            "events": ", ".join(w["contains"]), "seen": f"{w['coverage']:.0%}", "score": round(h.score, 3),
            "series": w["series_id"],
        })  # fmt: skip
    return pl.DataFrame(rows)


def run(path: Path, k: int, n: int | None) -> None:
    data = folder(n, "windows")
    timeline, index = Timeline.load(data), Index(pl.read_parquet(data / "windows.parquet"))
    baseline, s = Baseline(timeline, index), sk.load(path)
    baseline.costs(s)  # warm up the GPU so the time below is what a coach would feel
    started = time.time()
    hits = index.distinct(baseline.costs(s), index.allowed(s), k)
    took = time.time() - started
    with pl.Config(tbl_rows=k, tbl_cols=20, tbl_width_chars=220, fmt_str_lengths=60, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True):  # fmt: skip
        print(f"{s.name}: best {len(hits)} moments in {took:.2f}s")
        print(show(hits, index, pl.read_parquet(data / "games.parquet")))

