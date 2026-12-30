"""How well each moment fits a drawing, compared in one of three ways.

embeddings  the encoder's vectors, one per player for each 30 s window
distances   how far each player was from where the drawing puts them. Nothing is learned
shuffled    random. Only there to show whether ranking helps at all

Every ranker gives a value from 0 to 1 on the same scale: how few random moments are closer.
"""

import hashlib
import json
import time
from pathlib import Path

import numpy as np
import polars as pl
import torch

from ghostline import config, gamestate
from ghostline.encoder import Encoder, Query, embed_rows, encode_sketches, match, read_model
from ghostline.geometry import mirror_uv
from ghostline.search import device
from ghostline.sketch import Sketch, slot
from ghostline.tokens import Tokenizer, from_sketch
from ghostline.trials import versions
from ghostline.windows import MISSING, Timeline, folder

STEP = 5  # drawings are tried every this many seconds, like the windows
BATCH = 512  # windows embedded at once
DEAD, UNSEEN = 10.0, 1000.0  # where such a player is put, in maps. Nobody dead is near anything, and unseen is further still


def value(closeness: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """0 for the worst fit, 1 if only top_share of random moments fit better, evenly in powers of ten."""
    ordered = np.sort(reference)
    better = len(ordered) - np.searchsorted(ordered, closeness, "left")
    share = np.maximum(better, 1) / len(ordered)
    return np.clip(np.log(share) / np.log(config.load()["story"]["top_share"]), 0, 1).astype(np.float32)


def moments(states: gamestate.Situations) -> np.ndarray:
    """Random (row, view) pairs from every game, always the same ones. What a drawing's fit is compared with.

    Each row comes from both sides, so swapping the teams never changes a result.
    """
    rng, inside = np.random.default_rng(config.load()["seed"]), states.alive[:, 0] != gamestate.UNKNOWN
    length = config.load()["windows"]["length_s"]
    rows = np.flatnonzero(inside & (states.second % STEP == 0) & (states.last - np.arange(len(states.last)) >= length))
    rows = np.sort(rng.choice(rows, min(config.load()["story"]["reference"] // 2, len(rows)), replace=False))
    return np.stack([np.tile(rows, 2), np.repeat([0, 1], len(rows))], 1)


class Shuffled:
    """No ranking: any moment with the right facts is as good as another."""

    def __init__(self, seed: int = 0) -> None:
        self.rng = np.random.default_rng(seed)

    def fit(self, drawings: list[Sketch], rows: np.ndarray, view: int) -> np.ndarray:
        return self.rng.random(len(rows)).astype(np.float32)


class Distances:
    """The simple search's cost of each drawing, with every play at the speed it was drawn."""

    def __init__(self, timeline: Timeline, states: gamestate.Situations, alive: np.ndarray | None = None) -> None:
        self.last, self.reference = states.last, moments(states)
        # Someone dead or unseen is put far off the map, so one lookup tells where everyone is and whether they are there.
        uv = np.where((timeline.state == MISSING)[..., None], UNSEEN, timeline.uv)
        uv[~(timeline.alive if alive is None else alive)] = DEAD  # dead counts, seen or not
        self.u, self.v = (torch.from_numpy(uv[..., i].astype(np.float16)) for i in (0, 1))  # apart, as that is much faster

    def fit(self, drawings: list[Sketch], rows: np.ndarray, view: int) -> np.ndarray:
        if not len(rows):
            return np.zeros(0, np.float32)
        usual = np.concatenate([self._closeness(drawings, self.reference[self.reference[:, 1] == v, 0], v) for v in (0, 1)])
        return value(self._closeness(drawings, rows, view), usual)

    def _closeness(self, drawings: list[Sketch], rows: np.ndarray, view: int) -> np.ndarray:
        """Minus the cost of the best drawing."""
        parts = [np.min([self._cost(s, some, view) for s in drawings], axis=0) for some in np.array_split(rows, len(rows) // 50_000 + 1)]
        return -np.concatenate(parts)

    def _cost(self, s: Sketch, rows: np.ndarray, view: int) -> np.ndarray:
        """Average distance to where the drawing puts each player, with the best role for those without one."""
        total, seen = np.zeros(len(rows), np.float32), {}
        for team in (0, 1):
            players = [p for p in s.players if p.team == team]
            taken = {p.role for p in players if p.role is not None}
            table = {0: np.zeros(len(rows), np.float32)}  # the roles used so far -> the least they can cost
            for p in players:
                each = np.mean([self._away(rows, t, (u, v), team, view, seen) for t, u, v in p.points], axis=0)
                grown = {}
                for used, cost in table.items():
                    for role in [p.role] if p.role is not None else sorted(set(range(5)) - taken):
                        if not used >> role & 1:
                            both, new = used | 1 << role, cost + each[:, role]
                            grown[both] = np.minimum(grown[both], new) if both in grown else new
                table = grown
            total += np.min(list(table.values()), axis=0)
        return total / len(s.players)

    def _away(self, rows: np.ndarray, second: float, spot: tuple[float, float], team: int, view: int, seen: dict) -> np.ndarray:
        """[rows, 5] how far each player of a team was from a spot, a few seconds early or late. A fixed cost if unseen.

        seen keeps where a team was around a second, as most players are drawn at the same few.
        """
        c, key = config.load()["search"], (round(second), team)
        if key not in seen:
            slack = np.arange(-c["time_slack_s"], c["time_slack_s"] + 1)[:, None]
            at = torch.from_numpy(np.clip(rows + key[0] + slack, 0, self.last[rows]).ravel())
            first = slot(view, team, 0)
            seen[key] = [x[:, first : first + 5].index_select(0, at).float().view(len(slack), -1, 5) for x in (self.u, self.v)]
        (u, v), (a, b) = seen[key], mirror_uv(*spot) if view else spot
        best = ((u - a).square_() + (v - b).square_()).amin(0).sqrt_().numpy()
        return np.where(best > UNSEEN / 2, np.float32(c["missing_cost"]), np.minimum(best, np.float32(c["d_max"])))


class Vectors:
    """Version 16's ten vectors for every regular window from both sides, on disk.

    A window is embedded the first time it is needed, so a search that already knows which plays
    have the right facts doesn't wait for the rest. `ghostline vectors` does them all ahead.
    """

    def __init__(self, n: int | str | None, timeline: Timeline, states: gamestate.Situations) -> None:
        name = config.load()["trials"]["chosen"]
        weights = folder(None, "trials") / name / "model.pt"  # the model trained on every game, also for a sample
        if not weights.exists():
            raise ValueError(f"The full encoder isn't at {weights}. Copy it there, or set [story].rank_by to distances.")
        self.model: Encoder = read_model(weights, versions()[name])
        self.timeline, self._tokens = timeline, None
        inside = states.alive[:, 0] != gamestate.UNKNOWN
        room = states.last - np.arange(len(states.last)) >= self.model.seconds
        self.rows = np.flatnonzero(inside & room & (states.second % STEP == 0))
        self.place = np.full(len(states.last), -1, np.int64)
        self.place[self.rows] = np.arange(len(self.rows))
        self._open(folder(n, "story"), weights, timeline)

    def _open(self, out: Path, weights: Path, timeline: Timeline) -> None:
        """Vectors from another model or other games are never mixed in."""
        made = hashlib.sha256(weights.read_bytes())
        for part in (self.rows, timeline.state[self.rows], timeline.uv[self.rows]):
            made.update(np.ascontiguousarray(part).tobytes())
        made_from, note = made.hexdigest(), out / "vectors.json"
        same = note.exists() and json.loads(note.read_text())["made_from"] == made_from
        mode = "r+" if same else "w+"
        width = self.model.options["width"]
        self.kept = np.memmap(out / "vectors.f16", np.float16, mode, shape=(len(self.rows), 2, 10, width))
        self.done = np.memmap(out / "vectors.done", np.uint8, mode, shape=(len(self.rows), 2))
        note.write_text(json.dumps({"made_from": made_from, "windows": len(self.rows)}))

    def fill(self, at: np.ndarray, view: int, report: bool = False) -> None:
        """Embed the windows at these places that aren't on disk yet."""
        todo = at[self.done[at, view] == 0]
        if not len(todo):
            return
        if self._tokens is None:
            self._tokens = Tokenizer(self.timeline, device(), self.model.options)
        started = time.time()
        for first in range(0, len(todo), BATCH):
            some = todo[first : first + BATCH]
            row = torch.from_numpy(self.rows[some]).to(device())
            self.kept[some, view] = embed_rows(self.model, self._tokens, row, torch.full_like(row, view), BATCH).cpu().numpy()
            self.done[some, view] = 1
            if report and first // BATCH % 40 == 0:
                rate = (first + len(some)) / (time.time() - started)
                print(f"side {view}: {first + len(some)} of {len(todo)}, {(len(todo) - first) / rate / 60:.0f} min left", flush=True)


class Embeddings:
    """The encoder's likeness between a drawing and the window that has it in the middle."""

    def __init__(self, vectors: Vectors, states: gamestate.Situations) -> None:
        self.vectors, self.reference = vectors, moments(states)

    @torch.no_grad()
    def fit(self, drawings: list[Sketch], rows: np.ndarray, view: int) -> np.ndarray:
        if not len(rows):
            return np.zeros(0, np.float32)
        by_start = {}  # drawings of one length look at the same windows, so those are read once
        for query, start in map(self._encode, drawings):
            by_start.setdefault(start, []).append(query)
        best = np.max([self._likeness(some, rows - start, view) for start, some in by_start.items()], axis=0)
        usual, queries = np.zeros(len(self.reference), np.float32), sum(by_start.values(), [])
        for v in (0, 1):
            mine = self.reference[:, 1] == v
            usual[mine] = self._likeness(queries, self.reference[mine, 0], v)
        fitted = value(best, usual)
        fitted[~np.isfinite(best)] = 0  # too near the start or end of a game for a whole window
        return fitted

    def _encode(self, s: Sketch) -> tuple[Query, int]:
        """The drawing, placed as near the middle of a window as the encoder was trained to look."""
        model, dev = self.vectors.model, device()
        q = encode_sketches(model, from_sketch(s).to(dev), torch.tensor([s.seconds], device=dev))
        starts = model.options["starts_s"]
        fits = [i for i, first in enumerate(starts) if first == 0 or first + s.seconds <= model.seconds]
        i = min(fits, key=lambda i: abs(starts[i] - (model.seconds - s.seconds) / 2))
        return Query(q.z[:, i : i + 1], q.starts[:, i : i + 1], q.fits, q.drawn), starts[i]

    def _likeness(self, queries: list[Query], windows: np.ndarray, view: int) -> np.ndarray:
        """The best cosine of any of the drawings with each window. Minus infinity where there is no window."""
        out = np.full(len(windows), -np.inf, np.float32)
        place = self.vectors.place[np.maximum(windows, 0)]
        known = np.flatnonzero((place >= 0) & (windows >= 0))
        self.vectors.fill(place[known], view)
        for some in np.array_split(known, len(known) // 16384 + 1):
            z = torch.from_numpy(self.vectors.kept[place[some], view]).to(device()).float()
            out[some] = torch.stack([match(q, z)[0] for q in queries]).amax(0).cpu().numpy()
        return out


def prepare(n: int | str | None) -> None:
    """Embed every window ahead of time. It carries on where it stopped. Validation games come first."""
    data = folder(n, "windows")
    states = gamestate.Situations.load(data)
    vectors = Vectors(n, Timeline.load(data), states)
    games = pl.read_parquet(data / "games.parquet").sort("offset")
    split = games["split"].to_numpy()[np.searchsorted(games["offset"].to_numpy(), vectors.rows, "right") - 1]
    for name in ("validation", "train", "test"):
        at = np.flatnonzero(split == name)
        print(f"{name}: {len(at)} windows from both sides", flush=True)
        for view in (0, 1):
            vectors.fill(at, view, report=True)
    print("Every window is ready")
