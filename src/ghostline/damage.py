"""How much damage each player took from the other team, every 5 seconds.

The feed only gives running totals, when a monster falls: about every 4 minutes. A small model
fills in between. For each player and 5 s step it guesses the damage taken from who was near,
who used an ultimate and who died, and it learns only from its guesses having to add up to the
recorded totals. Nobody tells it what a fight is, and nothing here says that one happened.

Jungle camps, towers and Baron hurt too. So what is kept is the guess, minus what the model
guesses for the same player at the same place with no enemies around.
"""

import json
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import polars as pl
import torch
from torch import nn

from ghostline import config, gamestate
from ghostline.feed import game_events, read_envelopes
from ghostline.roles import ROLES
from ghostline.tactic_facts import _events
from ghostline.windows import MISSING, Timeline, folder

STEP = 5  # seconds
REACH = 15  # an ultimate or a death says something about this many seconds before and after it
FAR = 0.5  # distances are cut here, half the map
SCALE = 1000.0  # damage is learned in thousands
OWN = ["top", "jungle", "mid", "bot", "support", "minute", "alive", "unseen", "u", "v", "ally_1", "ally_2"]
ENEMY = ["enemy_1", "enemy_2", "enemy_3"]  # closeness, 1 when on top of the player and 0 at FAR
ACTS = [f"{kind}_{who}_{when}" for kind in ("ultimate", "death") for who in ("self", "ally", "enemy") for when in ("before", "after")]
NAMES = OWN + ENEMY + ACTS


def _totals(path: Path) -> list[tuple]:
    """Every full snapshot of one series: how much each player had taken by then."""
    out = []
    for ge in game_events(read_envelopes(path)):
        if ge.event.get("includesFullState") and ge.clock is not None:
            for team in ge.game.get("teams") or []:
                out += [(ge.game_id, ge.clock, p["id"], p["damageTaken"]) for p in team.get("players") or [] if "damageTaken" in p]
    return out


def between(totals: pl.DataFrame, games: pl.DataFrame, people: pl.DataFrame) -> pl.DataFrame:
    """Damage taken between two snapshots, as (split, slot, first row, last row, damage)."""
    order = ["game_id", "slot", "clock_s"]
    return (
        totals.join(games.select("game_id", "offset", "duration_s", "split"), on="game_id").join(people, on=["game_id", "player_id"])
        .filter(pl.col("clock_s").is_between(0, pl.col("duration_s")))
        # A corrected total can be lower than one before it. The last word at a second counts.
        .unique(["game_id", "slot", "clock_s"], keep="last", maintain_order=True).sort(order)
        .with_columns(since=pl.col("clock_s").shift(1).over("game_id", "slot"), taken=pl.col("taken").diff().over("game_id", "slot"))
        .filter(pl.col("taken") >= 0, pl.col("clock_s") - pl.col("since") >= 4 * STEP)
        .select("split", "slot", "taken", first=pl.col("offset") + pl.col("since"), last=pl.col("offset") + pl.col("clock_s"))
    )  # fmt: skip


def places(timeline: Timeline, inside: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where everyone was at each step, on a line between two sightings, and the seconds to the nearest one."""
    n = len(inside)
    rows = np.arange(0, n, STEP)
    uv, unseen = np.zeros((len(rows), 10, 2), np.float32), np.zeros((len(rows), 10), np.float32)
    for slot in range(10):
        seen = np.flatnonzero((timeline.state[:, slot] != MISSING) & inside)
        after = np.clip(np.searchsorted(seen, rows), 0, len(seen) - 1)
        a, b = seen[np.maximum(after - 1, 0)], seen[after]
        share = np.clip((rows - a) / np.maximum(b - a, 1), 0, 1)[:, None]
        uv[:, slot] = timeline.uv[a, slot] * (1 - share) + timeline.uv[b, slot] * share
        unseen[:, slot] = np.minimum(np.abs(rows - a), np.abs(b - rows))
    return uv, unseen


def features(timeline: Timeline, states: gamestate.Situations, events: pl.DataFrame) -> np.ndarray:
    """[steps, 10, names] what the model reads."""
    inside = states.alive[:, 0] != gamestate.UNKNOWN
    rows = np.arange(0, len(inside), STEP)
    uv, unseen = places(timeline, inside)
    out = np.zeros((len(rows), 10, len(NAMES)), np.float16)
    col = {name: i for i, name in enumerate(NAMES)}
    for slot in range(10):
        out[:, slot, slot % 5] = 1
    alive = timeline.alive[rows]
    out[..., col["minute"]] = (states.second[rows, None] / 1800).clip(0, 2)
    out[..., col["alive"]] = alive
    out[..., col["unseen"]] = np.minimum(unseen, 30) / 30
    own = uv.copy()
    own[:, 5:] = 1 - uv[:, 5:, ::-1]  # everyone's own base is bottom left
    out[..., col["u"]], out[..., col["v"]] = own[..., 0], own[..., 1]
    for first in range(0, len(rows), 50_000):
        some = slice(first, first + 50_000)
        away = np.linalg.norm(uv[some, :, None] - uv[some, None], axis=-1)
        close = 1 - np.minimum(away, FAR) / FAR
        close *= alive[some][:, None] * alive[some][:, :, None]
        close[:, range(10), range(10)] = 0
        for side in (0, 1):
            us, them = slice(5 * side, 5 * side + 5), slice(5 - 5 * side, 10 - 5 * side)
            out[some, us, col["ally_1"] : col["ally_2"] + 1] = -np.sort(-close[:, us, us], -1)[..., :2]
            out[some, us, col["enemy_1"] : col["enemy_3"] + 1] = -np.sort(-close[:, us, them], -1)[..., :3]

    events = events.sort("row")
    row, slot = events["row"].to_numpy(), events["slot"].to_numpy()
    ultimate = (events["kind"] == "ultimate").to_numpy()
    # Some champions use theirs every few seconds. Each use then says less: together they count as ten a game.
    game = np.cumsum(np.diff(inside.astype(np.int8), prepend=0) == 1)[row]
    weight = np.ones(len(row), np.float32)
    keys, at, uses = np.unique(game[ultimate] * 10 + slot[ultimate], return_inverse=True, return_counts=True)
    weight[ultimate] = np.minimum(1, 10 / uses[at])
    where = uv[np.minimum(row // STEP, len(rows) - 1), slot]
    known = events["u"].is_not_null().to_numpy()
    where[known] = events.select("u", "v").to_numpy().astype(np.float32)[known]
    total = np.zeros((len(rows), 10, len(ACTS)), np.float32)
    for shift in range(-(REACH // STEP), REACH // STEP + 1):
        step = row // STEP + shift
        ok = (step >= 0) & (step < len(rows))
        step, r, s, u = step[ok], row[ok], slot[ok], ultimate[ok]
        gap = rows[step] - r  # below 0 is before it happened
        fade = weight[ok] * np.maximum(0, 1 - np.abs(gap) / (REACH + STEP))
        near = 1 - np.minimum(np.linalg.norm(uv[step] - where[ok][:, None], axis=-1), FAR) / FAR  # [events, 10]
        near = near**2 * fade[:, None]
        near[np.arange(len(s)), s] = fade
        who = np.where(np.arange(10)[None] == s[:, None], 0, np.where(np.arange(10)[None] // 5 == s[:, None] // 5, 1, 2))
        name = (~u)[:, None] * 6 + who * 2 + (gap >= 0)[:, None]
        np.add.at(total, (step[:, None], np.arange(10)[None], name), near)
    out[..., col[ACTS[0]] :] = np.minimum(total, 8)
    return out


class Guess(nn.Module):
    """Damage a player takes in one step, in thousands. Never below zero."""

    def __init__(self) -> None:
        super().__init__()
        self.net = nn.Sequential(nn.Linear(len(NAMES), 64), nn.GELU(), nn.Linear(64, 64), nn.GELU(), nn.Linear(64, 1))
        nn.init.constant_(self.net[-1].bias, -3.0)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return nn.functional.softplus(self.net(x))[..., 0]


def alone(x: torch.Tensor) -> torch.Tensor:
    """The same moments with no enemies around, and nobody dying or using an ultimate."""
    x = x.clone()
    x[..., len(OWN) :] = 0
    return x


def add_up(model: Guess, x: torch.Tensor, parts: pl.DataFrame, chosen: np.ndarray) -> torch.Tensor:
    """The guess for each stretch between two snapshots."""
    a, b = (parts[k].to_numpy()[chosen] for k in ("first", "last"))
    a, b = a // STEP + 1, b // STEP + 1
    of = np.repeat(np.arange(len(chosen)), b - a)
    step = np.arange(len(of)) - np.repeat(np.cumsum(b - a) - (b - a), b - a) + np.repeat(a, b - a)
    slot = np.repeat(parts["slot"].to_numpy()[chosen], b - a)
    each = model(x[torch.from_numpy(step), torch.from_numpy(slot)].float())
    return torch.zeros(len(chosen)).index_add(0, torch.from_numpy(of), each)


def explained(guess: np.ndarray, truth: np.ndarray) -> float:
    return float(1 - ((guess - truth) ** 2).sum() / ((truth - truth.mean()) ** 2).sum())


def learn(x: torch.Tensor, parts: pl.DataFrame, epochs: int, seed: int, hide: tuple[str, ...] = ()) -> tuple[Guess, list[float]]:
    """Train on the training games. Returns the model and how much of the validation damage it explains after each round."""
    torch.manual_seed(seed)
    rng, model = np.random.default_rng(seed), Guess()
    if hide:
        x = x.clone()
        x[..., [NAMES.index(h) for h in hide]] = 0
    train, held = (np.flatnonzero((parts["split"] == s).to_numpy()) for s in ("train", "validation"))
    truth = torch.from_numpy(parts["taken"].to_numpy().astype(np.float32) / SCALE)
    size = 1024
    todo = torch.optim.AdamW(model.parameters(), 3e-3, weight_decay=1e-4)
    plan = torch.optim.lr_scheduler.OneCycleLR(todo, 6e-3, total_steps=epochs * (len(train) // size))
    scores = []
    for _ in range(epochs):
        for some in np.array_split(rng.permutation(train), len(train) // size):
            loss = nn.functional.huber_loss(add_up(model, x, parts, some).add(0.05).sqrt(), truth[some].add(0.05).sqrt())
            todo.zero_grad()
            loss.backward()
            todo.step()
            if plan.last_epoch < plan.total_steps - 1:
                plan.step()
        with torch.no_grad():
            guess = torch.cat([add_up(model, x, parts, p) for p in np.array_split(held, 8)])
        scores.append(explained(guess.numpy(), truth[held].numpy()))
    return model, scores


@torch.no_grad()
def from_enemies(model: Guess, x: np.ndarray) -> np.ndarray:
    """[steps, 10] the damage each player took because enemies were there."""
    out = np.zeros(x.shape[:2], np.float32)
    for first in range(0, len(x), 20_000):
        some = torch.from_numpy(x[first : first + 20_000]).float()
        out[first : first + 20_000] = (model(some) - model(alone(some))).clamp(min=0).numpy() * SCALE
    return out


class Hurt:
    """How much the teams hurt each other around any place, at any time."""

    def __init__(self, damage: np.ndarray, uv: np.ndarray) -> None:
        self.damage, self.uv = damage, uv  # [steps, 10] and [steps, 10, 2]
        self.around = lru_cache(maxsize=16)(self._around)  # a search asks about the same few places again and again

    def _around(self, u: float, v: float, reach: float) -> np.ndarray:
        """Damage up to each step, counted from the first. A player right there counts in full, one at `reach` not at all."""
        away = (self.uv[..., 0].astype(np.float32) - u) ** 2 + (self.uv[..., 1].astype(np.float32) - v) ** 2
        near = np.maximum(0, 1 - away / reach**2)
        return np.concatenate([[0.0], np.cumsum((self.damage * near).sum(1), dtype=np.float64)])


def load(n: int | str | None) -> Hurt | None:
    """What `ghostline damage` worked out, if it has run."""
    out = config.ROOT / config.load()["artifacts"] / ("damage" if n is None else f"damage_{n}")
    if not (out / "hurt.npy").exists():
        return None
    return Hurt(np.load(out / "hurt.npy"), np.load(out / "places.npy"))


def run(n: int | None) -> None:
    """Read the totals from the feed, learn from them, and estimate every 5 seconds of every game."""
    c, out, clean, windows = config.load(), folder(n, "damage"), folder(n, "clean"), folder(n, "windows")
    games, timeline, states = pl.read_parquet(windows / "games.parquet"), Timeline.load(windows), gamestate.Situations.load(windows)
    timeline.alive = gamestate.living(clean, games, len(timeline.state))
    x = features(timeline, states, _events(clean, games))
    weights = folder(None, "damage") / "model.pt"  # a sample is too small to learn from, so it borrows the full model
    if n is None:
        files, started = sorted((config.data_dir() / "lol").glob("events_*")), time.time()
        with ProcessPoolExecutor(8) as pool:
            rows = [row for part in pool.map(_totals, files, chunksize=8) for row in part]
        totals = pl.DataFrame(rows, orient="row", schema={"game_id": pl.String, "clock_s": pl.Int64, "player_id": pl.String, "taken": pl.Float64})
        print(f"{len(totals)} totals read in {time.time() - started:.0f} s", flush=True)
        slot = pl.col("role").replace_strict({r: i for i, r in enumerate(ROLES)}, return_dtype=pl.Int64) + 5 * (pl.col("side") == "red")
        people = pl.read_parquet(clean / "participants.parquet").select("game_id", "player_id", slot=slot)
        model, scores = learn(torch.from_numpy(x), between(totals, games, people), c["damage"]["rounds"], c["seed"])
        torch.save(model.state_dict(), weights)
        (out / "report.json").write_text(json.dumps({"validation_explained": scores}))
        print("Share of the damage in validation games it explains, by round: " + ", ".join(f"{s:.0%}" for s in scores))
    elif not weights.exists():
        raise SystemExit("Run `ghostline damage` on all games first. A sample is too small to learn from.")
    model = Guess()
    model.load_state_dict(torch.load(weights, weights_only=True))
    np.save(out / "hurt.npy", from_enemies(model, x))
    np.save(out / "places.npy", places(timeline, states.alive[:, 0] != gamestate.UNKNOWN)[0].astype(np.float16))
    print(f"Damage every {STEP} s is in {out}")
