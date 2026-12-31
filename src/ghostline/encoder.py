"""The learned search: a small transformer that puts a sketch near the moment it shows."""

import json
import math
import time
from dataclasses import dataclass, fields, replace
from pathlib import Path

import numpy as np
import polars as pl
import torch
from torch import nn
from torch.nn import functional as nnf

from ghostline import config, teacher
from ghostline.search import Index, Match, device
from ghostline.sketch import Sketch
from ghostline.tokens import NO_ROLE, Tokenizer, Tokens, from_sketch
from ghostline.windows import Timeline, folder


class Block(nn.Module):
    def __init__(self, width: int, heads: int) -> None:
        super().__init__()
        self.heads = heads
        self.norm1, self.norm2 = nn.LayerNorm(width), nn.LayerNorm(width)
        self.qkv, self.out = nn.Linear(width, 3 * width), nn.Linear(width, width)
        self.mlp = nn.Sequential(nn.Linear(width, 2 * width), nn.GELU(), nn.Linear(2 * width, width))

    def forward(self, x: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        b, n, w = x.shape
        q, k, v = self.qkv(self.norm1(x)).view(b, n, 3, self.heads, w // self.heads).permute(2, 0, 3, 1, 4)
        x = x + self.out(nnf.scaled_dot_product_attention(q, k, v, attn_mask=mask).transpose(1, 2).reshape(b, n, w))
        return x + self.mlp(self.norm2(x))


class Encoder(nn.Module):
    """Reads a set of observations in any order and returns 128-number directions.

    One for the whole set, shaped [batch, 128], or with per_player one each, [batch, players, 128].
    """

    def __init__(self, options: dict | None = None) -> None:
        super().__init__()
        self.options = c = options or config.load()["encoder"]
        width = c["width"]
        self.role, self.team = nn.Embedding(6, width), nn.Embedding(2, width)
        self.life, self.source = nn.Embedding(3, width), nn.Embedding(2, width)
        self.register_buffer("place_waves", math.pi * 2.0 ** torch.arange(6))
        self.register_buffer("time_waves", math.pi * 2.0 ** torch.arange(4))
        self.place = nn.Linear(2 * (2 * 6) + 2 * 4, width)
        self.summary = nn.Parameter(torch.zeros(1, 1, width))
        self.blocks = nn.ModuleList(Block(width, c["heads"]) for _ in range(c["layers"]))
        self.norm, self.head = nn.LayerNorm(width), nn.Linear(width, width)
        self.seconds = config.load()["windows"]["length_s"]
        if c["movement"]:
            self.move = nn.Linear(4, width)
        if c["all_known"]:
            # One token per player: every second of their path at once, with gaps left at zero.
            each = 2 * (2 * 6) + 2 + (2 if c["movement"] else 0)
            self.path = nn.Sequential(nn.Linear((self.seconds + 1) * each, 2 * width), nn.GELU(), nn.Linear(2 * width, width))
        # Scores that average several players are less spread out, so let training pick the scale.
        self.sharpness = nn.Parameter(torch.tensor(1 / c["temperature"]).log(), requires_grad=c["per_player"])

    def forward(self, t: Tokens, is_sketch: bool) -> torch.Tensor:
        if self.options["all_known"] and not is_sketch:
            x, real, player = self._paths(t)
        else:
            x, real, player = self._points(t, is_sketch), t.real, t.player
        x = torch.cat([self.summary.expand(len(x), -1, -1), x], 1)
        everything = torch.cat([real.new_ones(len(x), 1), real], 1)
        mask = torch.zeros(everything.shape, device=x.device).masked_fill(~everything, -torch.inf)[:, None, None]
        for block in self.blocks:
            x = block(x, mask)
        if self.options["per_player"]:
            players = 10 if not is_sketch else int(player.max()) + 1
            seen = real[..., None].to(x.dtype)
            total = x.new_zeros(len(x), players, x.shape[-1]).scatter_add(1, player[..., None].expand(-1, -1, x.shape[-1]), x[:, 1:] * seen)
            count = x.new_zeros(len(x), players, 1).scatter_add(1, player[..., None], seen)
            # A player nobody saw is described by the rest of the window.
            x = torch.where(count > 0, total / count.clamp(min=1), x[:, :1])
        else:
            x = x[:, 0]
        return nnf.normalize(self.head(self.norm(x)), dim=-1)

    def _paths(self, t: Tokens) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        n, seconds = len(t.role), self.seconds + 1
        at = (t.uv[..., None] * self.place_waves).flatten(-2)
        parts = [at.sin(), at.cos(), torch.ones_like(t.uv[..., :1]), t.life[..., None].to(at.dtype)]
        if self.options["movement"]:
            parts.append(t.move[..., :2])
        seen = (torch.cat(parts, -1) * t.real[..., None]).view(n, seconds, 10, -1)
        one = lambda x: x.view(n, seconds, 10)[:, 0]
        x = self.path(seen.transpose(1, 2).flatten(2)) + self.role(one(t.role)) + self.team(one(t.team)) + self.source.weight[0]
        return x, t.real.view(n, seconds, 10).any(1), one(t.player)

    def _points(self, t: Tokens, is_sketch: bool) -> torch.Tensor:
        at = (t.uv[..., None] * self.place_waves).flatten(-2)
        when = (t.time / self.seconds)[..., None] * self.time_waves
        waves = torch.cat([at.sin(), at.cos(), when.sin(), when.cos()], -1)
        source = self.source.weight[int(is_sketch)]
        x = self.role(t.role) + self.team(t.team) + self.life(t.life) + self.place(waves) + source
        return x + self.move(t.move) if self.options["movement"] else x


@dataclass
class Query:
    """Encoded sketches: every start tried, and which real players each drawn player could be."""

    z: torch.Tensor  # [sketches, starts, players, width]
    starts: torch.Tensor  # [sketches, starts] False where the play would run past the window
    fits: torch.Tensor  # [sketches, players, window vectors]
    drawn: torch.Tensor  # [sketches, players]


def encode_sketches(model: Encoder, t: Tokens, seconds: torch.Tensor) -> Query:
    """seconds is how long each play lasts."""
    first = torch.tensor(model.options["starts_s"], device=t.uv.device)
    starts = first[None] + seconds[:, None] <= model.seconds
    starts[:, 0] = True
    b, s = len(t.role), len(first)
    again = Tokens(*(getattr(t, f.name).repeat_interleave(s, 0) for f in fields(t)))
    again.time = again.time + first.repeat(b)[:, None]
    z = model(again, True)
    if not model.options["per_player"]:
        yes = torch.ones(b, 1, 1, dtype=torch.bool, device=z.device)
        return Query(z.view(b, s, 1, -1), starts, yes, yes[:, :, 0])
    players = z.shape[1]
    # A mask and a maximum, because older Apple chips can't do scatter_reduce on whole numbers.
    theirs = (t.player[:, None] == torch.arange(players, device=z.device)[:, None]) & t.real[:, None]
    one = lambda x, start: torch.where(theirs, x[:, None], start).amax(-1)
    role, team = one(t.role, -1), one(t.team, -1)
    slot = torch.arange(10, device=z.device)
    fits = (team[..., None] == slot // 5) & ((role[..., None] == NO_ROLE) | (role[..., None] == slot % 5))
    drawn = team >= 0
    return Query(z.view(b, s, players, -1), starts, fits | ~drawn[..., None], drawn)


def match(q: Query, windows: torch.Tensor) -> torch.Tensor:
    """Cosine of each sketch with each window, shaped [sketches, windows].

    With one vector per player, each drawn player takes their best allowed match and the
    cosines are averaged. The best start counts.
    """
    b, s, p, w = q.z.shape
    windows = windows.view(len(windows), -1, w)
    each = (q.z.reshape(-1, w) @ windows.reshape(-1, w).T).view(b, s, p, len(windows), -1)
    if each.shape[-1] > 1:
        each = each.masked_fill(~q.fits[:, None, :, None], -torch.inf).amax(-1)
    else:
        each = each[..., 0]
    if p > 1:
        each = (each * q.drawn[:, None, :, None]).sum(2) / q.drawn.sum(1)[:, None, None]
    else:
        each = each[:, :, 0]
    return each.masked_fill(~q.starts[..., None], -torch.inf).amax(1) if s > 1 else each[:, 0]


def not_negatives(game: torch.Tensor, start: torch.Tensor) -> torch.Tensor:
    """Pairs that must not count as negatives: one game, within 60 seconds. Excludes the pair itself."""
    near = (start[:, None] - start[None]).abs() < config.load()["search"]["merge_s"]
    same = (game[:, None] == game[None]) & near
    return same & ~torch.eye(len(game), dtype=torch.bool, device=game.device)


def contrastive_loss(scores: torch.Tensor, skip: torch.Tensor, usable: torch.Tensor, target: torch.Tensor | None = None) -> torch.Tensor:
    """Each usable sketch should pick out its own window from all the others in the batch.

    A window whose own sketch had too few players still serves as a negative for the rest.
    Sketch i belongs to window i. Extra windows at the end are near misses. A target gives
    every window its share of the credit, instead of all of it going to the sketch's own.
    """
    scores = scores.masked_fill(skip, -torch.inf)
    if target is None:
        own = torch.arange(len(scores), device=scores.device)
        each = nnf.cross_entropy(scores, own, reduction="none")
    else:
        each = -(target * scores.log_softmax(1).masked_fill(skip, 0)).sum(1)
    return (each * usable).sum() / usable.sum()


class Batches:
    """Random windows from many games, several per game so some negatives are hard."""

    def __init__(self, index: Index, keep: np.ndarray, dev: torch.device) -> None:
        ids = np.flatnonzero(keep)
        ids = ids[np.argsort(index.game[ids], kind="stable")]
        _, first, count = np.unique(index.game[ids], return_index=True, return_counts=True)
        self.ids, self.first, self.count = (torch.from_numpy(a.astype(np.int64)).to(dev) for a in (ids, first, count))
        self.row, self.start, self.game = (torch.from_numpy(a.astype(np.int64)).to(dev) for a in (index.row, index.start, index.game))

    def draw(self, games: int, per_game: int, rng: torch.Generator) -> torch.Tensor:
        dev = self.ids.device
        g = torch.randint(len(self.first), (games,), device=dev, generator=rng).repeat_interleave(per_game)
        return self.ids[self.first[g] + (torch.rand(len(g), device=dev, generator=rng) * self.count[g]).long()]


class Pool:
    """Windows encoded a little while ago, for finding ones the model wrongly ranks high."""

    def __init__(self, model: Encoder, tok: Tokenizer, batches: Batches, rng: torch.Generator) -> None:
        self.options, self.batches = model.options, batches
        self.w = batches.draw(self.options["pool"], 1, rng)
        self.views = torch.randint(2, (len(self.w),), device=self.w.device, generator=rng)
        self.z = embed_rows(model, tok, batches.row[self.w], self.views)

    @torch.no_grad()
    def near_misses(self, q: Query, w: torch.Tensor, rng: torch.Generator) -> tuple[torch.Tensor, torch.Tensor]:
        """One high-ranked wrong window per sketch, from a random part of the pool.

        Each sketch is tried at one random start, which finds near misses five times faster.
        """
        start = torch.multinomial(q.starts.float(), 1, generator=rng)
        q = Query(q.z.gather(1, start[..., None, None].expand(-1, -1, *q.z.shape[2:])), q.starts.gather(1, start), q.fits, q.drawn)
        part = torch.randint(len(self.w), (len(self.w) // 8,), device=w.device, generator=rng)
        recent = self.z[part].float()
        scores = torch.cat([match(Query(*(getattr(q, f.name)[i : i + 64] for f in fields(q))), recent) for i in range(0, len(w), 64)])
        game, start = self.batches.game, self.batches.start
        same = (game[w][:, None] == game[self.w[part]][None]) & ((start[w][:, None] - start[self.w[part]][None]).abs() < config.load()["search"]["merge_s"])
        top = scores.masked_fill(same, -torch.inf).topk(self.options["near_miss_top"], dim=1).indices
        chosen = part[top.gather(1, torch.randint(top.shape[1], (len(w), 1), device=w.device, generator=rng))[:, 0]]
        return self.w[chosen], self.views[chosen]


def wrong_length(t: Tokens, seconds: torch.Tensor, most: float, rng: torch.Generator) -> tuple[Tokens, torch.Tensor]:
    """The same sketches, as if the coach misjudged how long the play lasts. Never beyond a window."""
    limit = config.load()["windows"]["length_s"] / seconds
    factor = (2 * torch.rand(len(seconds), device=seconds.device, generator=rng) - 1).mul(math.log(most)).exp().minimum(limit)
    return replace(t, time=t.time * factor[:, None], move=(t.move / factor[:, None, None]).clamp(-2, 2)), seconds * factor


def train_step(model: Encoder, tok: Tokenizer, batches: Batches, rng: torch.Generator, pool: Pool | None = None) -> torch.Tensor:
    c = model.options
    games = round(c["batch_games"] * (1 - c["near_misses"]))
    w = batches.draw(games, c["windows_per_game"], rng)
    views = torch.randint(2, (len(w),), device=w.device, generator=rng)
    sketch, plays, usable = tok.simulate(batches.row[w], views, rng)
    seconds = plays[:, 1] - plays[:, 0]
    if c["wrong_length"] > 1:
        sketch, seconds = wrong_length(sketch, seconds, c["wrong_length"], rng)
    everything, sides = w, views
    if pool is not None:
        with torch.no_grad():
            q = encode_sketches(model, sketch, seconds)
        wrong, wrong_views = pool.near_misses(q, w, rng)
        extra = torch.randperm(len(w), device=w.device, generator=rng)[: c["batch_games"] * c["windows_per_game"] - len(w)]
        everything, sides = torch.cat([w, wrong[extra]]), torch.cat([views, wrong_views[extra]])
    row, game, start = batches.row[everything], batches.game[everything], batches.start[everything]
    skip = not_negatives(game, start)[: len(w)]
    windows = model(tok.windows(row, sides, rng), False)
    scores = match(encode_sketches(model, sketch, seconds), windows) * model.sharpness.exp()
    target = None
    if c["teacher"]:
        with torch.no_grad():
            cost = teacher.costs(tok, sketch, seconds, row, sides).masked_fill(skip, torch.inf)
            copied = (-cost / c["teacher_softness"]).softmax(1)
            own = torch.eye(len(w), len(row), device=w.device)
            target = c["teacher"] * copied + (1 - c["teacher"]) * own
    return contrastive_loss(scores, skip, usable, target)


@torch.no_grad()
def embed_rows(model: Encoder, tok: Tokenizer, row: torch.Tensor, views: torch.Tensor, batch: int = 4096) -> torch.Tensor:
    was = model.training
    model.eval()
    parts = [model(tok.windows(r, v), False).half() for r, v in zip(row.split(batch), views.split(batch))]
    model.train(was)
    return torch.cat(parts)


def embed_windows(model: Encoder, tok: Tokenizer, rows: np.ndarray) -> torch.Tensor:
    """Every window from both sides, shaped [2, windows, width] or [2, windows, players, width]."""
    row = torch.from_numpy(rows.astype(np.int64)).to(tok.device)
    out = None
    for view in (0, 1):
        for i in range(0, len(row), 65536):  # filled in place, as all games take several gigabytes
            part = row[i : i + 65536]
            z = embed_rows(model.eval(), tok, part, torch.full_like(part, view))
            out = z.new_empty(2, len(row), *z.shape[1:]) if out is None else out
            out[view, i : i + 65536] = z
    return out


class Learned:
    """Search with the encoder. Same shape of answer as the simple search: lower is better."""

    def __init__(self, model: Encoder, embeddings: torch.Tensor) -> None:
        self.model, self.embeddings = model.eval(), embeddings

    @torch.no_grad()
    def costs(self, s: Sketch) -> np.ndarray:
        dev = self.embeddings.device
        q = encode_sketches(self.model, from_sketch(s).to(dev), torch.tensor([s.seconds], device=dev))
        q.z = q.z.to(self.embeddings.dtype)
        return np.stack([(1 - match(q, side)[0]).float().cpu().numpy() for side in self.embeddings])


class Mixed:
    """Both searches together: the simple search's cost plus a share of the encoder's."""

    def __init__(self, simple, learned: Learned, weight: float) -> None:
        self.simple, self.learned, self.weight = simple, learned, weight

    def costs(self, s: Sketch) -> np.ndarray:
        return self.match(s).cost

    def match(self, s: Sketch) -> Match:
        """Both costs together, and where the simple search found the play inside each window."""
        found = self.simple.match(s)
        return replace(found, cost=found.cost + self.weight * self.learned.costs(s))


def load_model(n: int | None) -> Encoder:
    return read_model(folder(n, "encoder") / "model.pt", config.load()["encoder"])


def read_model(path: Path, options: dict) -> Encoder:
    model = Encoder(options).to(device())
    # The first model was saved before sharpness was stored. It is fixed there anyway.
    model.load_state_dict({"sharpness": model.sharpness.detach()} | torch.load(path, map_location=device(), weights_only=True))
    return model.eval()


@torch.no_grad()
def _check(model: Encoder, tok: Tokenizer, batches: Batches) -> dict:
    """Where does the right window rank among 8,192 validation windows? Always the same ones."""
    model.eval()
    rng = torch.Generator(tok.device).manual_seed(config.load()["seed"])
    w = batches.draw(1024, 8, rng)
    views = torch.randint(2, (len(w),), device=tok.device, generator=rng)
    z = embed_rows(model, tok, batches.row[w], views).float()
    sketch, plays, usable = tok.simulate(batches.row[w[:1024]], views[:1024], rng)
    q = encode_sketches(model, sketch, plays[:, 1] - plays[:, 0])
    scores = torch.cat([match(Query(*(getattr(q, f.name)[i : i + 64] for f in fields(q))), z) for i in range(0, 1024, 64)])
    skip = ((batches.game[w[:1024], None] == batches.game[w][None]) & ((batches.start[w[:1024], None] - batches.start[w][None]).abs() < 60))  # fmt: skip
    own = scores.diagonal()[:, None]
    rank = ((scores > own) & ~skip).sum(1)[usable]
    model.train()
    return {"top1": round((rank < 1).float().mean().item(), 3), "top10": round((rank < 10).float().mean().item(), 3), "median_rank": int(rank.median()) + 1}  # fmt: skip


def train(n: int | None) -> None:
    c = config.load()["encoder"]
    fit(c, n, folder(n, "encoder"), c["steps"] if n is None else c["sample_steps"])


def fit(c: dict, n: int | None, out: Path, steps: int) -> Encoder:
    """Train one encoder with these options. Keeps the best one on validation, never on test."""
    seed, dev, data = config.load()["seed"], device(), folder(n, "windows")
    windows = pl.read_parquet(data / "windows.parquet")
    index, tok = Index(windows), Tokenizer(Timeline.load(data), dev, c)
    part = lambda name: Batches(index, (windows["split"] == name).to_numpy(), dev)
    training, validation = part("train"), part("validation")
    torch.manual_seed(seed)
    rng, model = torch.Generator(dev).manual_seed(seed), Encoder(c).to(dev)
    optimiser = torch.optim.AdamW(model.parameters(), lr=c["learning_rate"], weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimiser, c["learning_rate"], total_steps=steps, pct_start=0.05)

    started, log, best, pool = time.time(), [], -1.0, None
    running = torch.zeros((), device=dev)
    for step in range(1, steps + 1):
        # Near misses mean nothing until the model can rank a little.
        if c["near_misses"] and step % c["pool_steps"] == 0:
            pool = Pool(model, tok, training, rng)
        loss = train_step(model, tok, training, rng, pool)
        optimiser.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimiser.step()
        schedule.step()
        running += loss.detach()
        every = min(c["check_every"], steps // 2)
        if step % every == 0:
            entry = {"step": step, "loss": round(running.item() / every, 3), **_check(model, tok, validation), "seconds": round(time.time() - started)}
            running.zero_()
            log.append(entry)
            print(json.dumps(entry), flush=True)
            if entry["top10"] > best:
                best = entry["top10"]
                torch.save(model.state_dict(), out / "model.pt")
    (out / "log.json").write_text(json.dumps({"parameters": sum(p.numel() for p in model.parameters()), "log": log}, indent=1))
    return read_model(out / "model.pt", c)


def embed(n: int | None) -> None:
    data, out = folder(n, "windows"), folder(n, "encoder")
    index, tok = Index(pl.read_parquet(data / "windows.parquet")), Tokenizer(Timeline.load(data), device())
    started = time.time()
    z = embed_windows(load_model(n), tok, index.row)
    np.save(out / "embeddings.npy", z.cpu().numpy())
    print(f"embedded {z.shape[1]} windows from both sides in {time.time() - started:.0f}s")
