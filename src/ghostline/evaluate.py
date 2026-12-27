"""Compare the two searches: self-recovery, champion leaks, and a blind grading pack."""

import csv
import json
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path

import numpy as np
import polars as pl
import torch

from ghostline import config, render, sketch as sk
from ghostline.encoder import Batches, Encoder, Learned, embed_windows, load_model
from ghostline.search import Baseline, Hit, Index, device
from ghostline.tokens import Tokenizer, to_sketches
from ghostline.windows import Timeline, folder

METHODS = ("baseline", "encoder")


def load_part(n: int | None, split: str | None) -> tuple[Timeline, Index]:
    """The timeline and windows of one split only, or everything."""
    data = folder(n, "windows")
    timeline, windows = Timeline.load(data), pl.read_parquet(data / "windows.parquet")
    if split:
        windows = windows.filter(pl.col("split") == split)
        w = config.load()["windows"]
        first, last = windows["row"].min(), windows["row"].max() + w["length_s"] + w["pad_s"]
        timeline = Timeline(*(getattr(timeline, a)[first:last] for a in ("uv", "state", "alive")))
        windows = windows.with_columns(pl.col("row") - first)
    return timeline, Index(windows)


def fake_sketches(timeline: Timeline, index: Index, count: int) -> list[dict]:
    """Simulated sketches of random windows, with what is needed to score them."""
    dev = torch.device("cpu")
    rng = torch.Generator().manual_seed(config.load()["seed"])
    tok, batches = Tokenizer(timeline, dev), Batches(index, np.ones(len(index.row), bool), dev)
    w = batches.draw(2 * count, 1, rng)
    views = torch.randint(2, (len(w),), generator=rng)
    tokens, plays, usable = tok.simulate(batches.row[w], views, rng)
    coverage = index.table["coverage"].to_numpy()
    out = []
    for i, s in enumerate(to_sketches(tokens, plays)):
        if usable[i] and len(out) < count:
            window = int(w[i])
            shift = int(index.start[window] - index.row[window])
            out.append({
                "sketch": s, "game": index.game[window], "view": int(views[i]), "coverage": float(coverage[window]),
                "play": (int(plays[i, 0]) + shift, int(plays[i, 1]) + shift),
                "players": len(s.players), "roles": s.players[0].role is not None,
            })  # fmt: skip
    return out


def with_length(item: dict, factor: float) -> dict:
    """The same sketch, drawn as if the play lasted this much longer or shorter. At most one window."""
    s = item["sketch"]
    f = min(factor, config.load()["windows"]["length_s"] / s.seconds)
    players = [replace(p, points=[(t * f, u, v) for t, u, v in p.points]) for p in s.players]
    return item | {"sketch": replace(s, players=players, seconds=s.seconds * f)}


def rank_of(hits: list[Hit], index: Index, item: dict) -> int | None:
    """Position of the first hit that shows the sketched play, from 1."""
    length, (start, end) = config.load()["windows"]["length_s"], item["play"]
    need = config.load()["evaluate"]["must_cover"] * (end - start)
    for i, h in enumerate(hits, 1):
        a = index.start[h.window]
        if index.game[h.window] == item["game"] and h.view == item["view"] and min(end, a + length) - max(start, a) >= need:
            return i
    return None


def ranks(method, index: Index, items: list[dict]) -> np.ndarray:
    everything, most = np.ones(len(index.row), bool), max(config.load()["evaluate"]["ks"])
    found = [rank_of(index.distinct(method.costs(i["sketch"]), everything, most), index, i) for i in items]
    return np.array([r or 10**6 for r in found])


def tune(n: int | None) -> None:
    """Try settings for the simple search on validation games, so the comparison is fair."""
    timeline, index = load_part(n, "validation")
    items = fake_sketches(timeline, index, 200)
    b, rows = Baseline(timeline, index), []
    for d_max, missing, slack in product((0.15, 0.25, 0.4), (0.05, 0.1, 0.15, 0.25), (1, 3)):
        if missing <= d_max:
            b.s = {**b.s, "d_max": d_max, "missing_cost": missing, "time_slack_s": slack}
            r = ranks(b, index, items)
            rows.append({"d_max": d_max, "missing_cost": missing, "time_slack_s": slack, **{f"R@{k}": round(float((r <= k).mean()), 3) for k in (1, 10, 50)}})
    table = pl.DataFrame(rows).sort("R@10", "R@1", descending=True)
    table.write_csv(folder(n, "evaluation") / "tuning.csv")
    with pl.Config(tbl_rows=8, tbl_hide_dataframe_shape=True):
        print(table.head(8))


def learned_search(model: Encoder, timeline: Timeline, index: Index) -> Learned:
    return Learned(model, embed_windows(model, Tokenizer(timeline, device(), model.options), index.row))


def recall(n: int | None) -> dict:
    timeline, index = load_part(n, "test")
    items = fake_sketches(timeline, index, config.load()["evaluate"]["sketches"])
    learned = learned_search(load_model(n), timeline, index)
    return recall_table({"baseline": ranks(Baseline(timeline, index), index, items), "encoder": ranks(learned, index, items)}, index, items)


def recall_table(found: dict[str, np.ndarray], index: Index, items: list[dict]) -> dict:
    """Recall per group of sketches, and how far every other search is from the first."""
    ks, rng = config.load()["evaluate"]["ks"], np.random.default_rng(config.load()["seed"])
    groups = {"all": np.ones(len(items), bool)}
    coverage, players = np.array([i["coverage"] for i in items]), np.array([i["players"] for i in items])
    roles = np.array([i["roles"] for i in items])
    groups |= {"coverage under 40%": coverage < 0.4, "coverage 40-70%": (coverage >= 0.4) & (coverage < 0.7), "coverage 70% or more": coverage >= 0.7}
    groups |= {f"{p} players drawn": players == p for p in range(2, 6)}
    groups |= {"roles given": roles, "no roles": ~roles}
    rows = [
        {"group": name, "sketches": int(g.sum()), **{f"{m} R@{k}": round(float((found[m][g] <= k).mean()), 3) for k in ks for m in found}}
        for name, g in groups.items() if g.any()
    ]  # fmt: skip
    draws = rng.integers(0, len(items), (2000, len(items)))
    (first, base), *others = found.items()
    gaps = {}
    for name, r in others:
        gap = gaps[f"{name}_minus_{first}_with_95pct_interval"] = {}
        for k in ks:
            diff = (r <= k).astype(float) - (base <= k)
            gap[f"R@{k}"] = [round(float(x), 3) for x in (diff.mean(), *np.quantile(diff[draws].mean(1), [0.025, 0.975]))]
    return {"windows_searched": len(index.row), "table": rows, **gaps}


def _champions(n: int | None) -> tuple[pl.DataFrame, list[str], list[str]]:
    """Who played what, the champions that flood the feed with ultimates, and ordinary ones."""
    clean = folder(n, "clean")
    players = pl.read_parquet(clean / "participants.parquet", columns=["game_id", "side", "player_id", "champion", "role"])
    casts = pl.scan_parquet(clean / "events.parquet").filter(pl.col("kind") == "ultimate").group_by("game_id", player_id="actor_id").len().collect()
    rate = (
        players.join(casts, on=["game_id", "player_id"], how="left").with_columns(pl.col("len").fill_null(0))
        .group_by("champion").agg(games=pl.len(), casts=pl.col("len").median()).filter(pl.col("games") >= (100 if n is None else 5))
    )  # fmt: skip
    busy = rate.sort("casts", descending=True).head(6)["champion"].to_list()
    usual = rate.sort((pl.col("casts") - rate["casts"].median()).abs(), "champion").head(6)["champion"].to_list()
    return players, busy, usual


def _auc(score: np.ndarray, truth: np.ndarray) -> float:
    order = score.argsort().argsort() + 1.0
    pos = truth.sum()
    return float((order[truth].sum() - pos * (pos + 1) / 2) / (pos * (len(truth) - pos)))


def leaks(n: int | None, model: Encoder | None = None) -> dict:
    """Can a simple classifier read "our" champions from the vectors? 0.5 means it can't at all."""
    players, busy, usual = _champions(n)
    model, rng, data = model or load_model(n), np.random.default_rng(config.load()["seed"]), {}
    for split in ("train", "test"):
        timeline, index = load_part(n, split)
        pick = np.sort(rng.choice(len(index.row), min(20000, len(index.row)), replace=False))
        z = embed_windows(model, Tokenizer(timeline, device(), model.options), index.row[pick])[0].flatten(1).float().cpu()
        games = index.table[pick]["game_id"]
        blue = players.filter(pl.col("side") == "blue").group_by("game_id").agg("champion")
        has = dict(blue.iter_rows())
        data[split] = (z, [set(has[g]) for g in games], index.table[pick]["snapshots"].to_numpy())
    out = {}
    for kind, names in (("spammable ultimates", busy), ("ordinary", usual)):
        for name in names:
            y = {s: np.array([name in c for c in data[s][1]]) for s in data}
            if min(y["train"].sum(), y["test"].sum()) < 200:
                continue
            x, t = data["train"][0], torch.from_numpy(y["train"].astype(np.float32))
            weight = torch.zeros(x.shape[1] + 1, requires_grad=True)
            fit = torch.optim.LBFGS([weight], max_iter=60)

            def closure():
                fit.zero_grad()
                balance = (len(t) - t.sum()) / t.sum()
                loss = torch.nn.functional.binary_cross_entropy_with_logits(x @ weight[:-1] + weight[-1], t, pos_weight=balance) + 1e-3 * weight.square().sum()
                loss.backward()
                return loss

            fit.step(closure)
            out[name] = {"kind": kind, "from_vector": round(_auc((data["test"][0] @ weight[:-1]).detach().numpy(), y["test"]), 3), "from_raw_snapshot_count": round(_auc(data["test"][2], y["test"]), 3)}  # fmt: skip
    return out


def champion_lift(n: int | None) -> dict:
    """Do results favour games with busy champions? 1.0 means no more than chance."""
    sketches = [sk.load(p) for p in sorted((config.ROOT / "sketches").glob("*.json"))]
    players, busy, _ = _champions(n)
    games = set(players.filter(pl.col("champion").is_in(busy))["game_id"])
    timeline, index = load_part(n, None)
    flag = index.table["game_id"].is_in(list(games)).to_numpy()
    z = torch.from_numpy(np.load(folder(n, "encoder") / "embeddings.npy")).to(device())
    out = {"champions": busy}
    for name, method in (("baseline", Baseline(timeline, index)), ("encoder", Learned(load_model(n), z))):
        got, expected = 0.0, 0.0
        for s in sketches:
            keep = index.allowed(s)
            hits = index.distinct(method.costs(s), keep, 50)
            got += np.mean([flag[h.window] for h in hits])
            expected += flag[keep].mean()
        out[name] = round(got / expected, 2)
    return out


def run(n: int | None) -> None:
    out = folder(n, "evaluation")
    parts = {"recall": recall, "champion_probe": leaks, "busy_champion_lift": champion_lift}
    with ProcessPoolExecutor(len(parts)) as pool:
        running = {name: pool.submit(part, n) for name, part in parts.items()}
        result = {name: job.result() for name, job in running.items()}
    (out / "results.json").write_text(json.dumps(result, indent=1))
    with pl.Config(tbl_rows=20, tbl_cols=20, tbl_width_chars=200, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True, fmt_str_lengths=40):
        print(pl.DataFrame(result["recall"]["table"]))
    print(json.dumps({k: v for k, v in result["recall"].items() if k != "table"}))
    print(json.dumps(result["champion_probe"]))
    print(json.dumps(result["busy_champion_lift"]))


def export_grading(n: int | None) -> None:
    """Top results of both searches on test games, mixed up and unlabelled, ready to grade."""
    out, top = folder(n, "grading"), config.load()["evaluate"]["grade_top"]
    if (out / "grades.csv").exists() and any(r["similar"].strip() for r in csv.DictReader(open(out / "grades.csv"))):
        raise SystemExit(f"{out / 'grades.csv'} already has grades in it. Move it away first.")
    timeline, index = load_part(n, "test")
    model = load_model(n)
    methods = {"baseline": Baseline(timeline, index), "encoder": learned_search(model, timeline, index)}
    rng, length = random.Random(config.load()["seed"]), config.load()["windows"]["length_s"]
    rows, key = [], []
    for path in sorted((config.ROOT / "sketches").glob("*.json")):
        s = sk.load(path)
        moments: list[dict] = []
        for name, method in methods.items():
            for rank, h in enumerate(index.distinct(method.costs(s), index.allowed(s), top), 1):
                # The same moment found by both searches is graded once.
                same = next((m for m in moments if name not in m["found"] and m["view"] == h.view and index.game[m["window"]] == index.game[h.window] and abs(index.start[m["window"]] - index.start[h.window]) <= 10), None)  # fmt: skip
                if same is None:
                    moments.append({"window": h.window, "view": h.view, "found": {name: rank}})
                else:
                    same["found"][name] = rank
        rng.shuffle(moments)
        drawing, cards = render.caption(render.draw_sketch(s), s.name), []
        for i, m in enumerate(moments, 1):
            card = render.caption(render.draw_moment(timeline, int(index.row[m["window"]]), m["view"], length, s), f"{i}")
            cards.append(card)
            (out / path.stem).mkdir(exist_ok=True)
            render.sheet([drawing, card], 2).save(out / path.stem / f"{i:02d}.png")
            rows.append({"sketch": path.stem, "description": s.name, "image": i, "similar": ""})
            key.append({"sketch": path.stem, "image": i, **m["found"]})
        render.sheet([drawing, *cards], 5).save(out / f"{path.stem}.png")
    with open(out / "grades.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (out / "answer_key.json").write_text(json.dumps(key))
    print(f"{len(rows)} moments to grade over {len({r['sketch'] for r in rows})} sketches, in {out.relative_to(config.ROOT)}")


def precision(grades: list[dict], key: list[dict], top: int) -> dict[str, dict[str, float]]:
    """P@top per method and sketch. Missing results count as wrong."""
    yes = {(g["sketch"], int(g["image"])) for g in grades if g["similar"].strip().lower() in ("1", "y", "yes")}
    out = {m: dict.fromkeys(sorted({k["sketch"] for k in key}), 0.0) for m in METHODS}
    for k in key:
        for m in METHODS:
            if k.get(m, top + 1) <= top and (k["sketch"], k["image"]) in yes:
                out[m][k["sketch"]] += 1 / top
    return out


def grade(n: int | None) -> None:
    out, top = folder(n, "grading"), config.load()["evaluate"]["grade_top"]
    grades = list(csv.DictReader(open(out / "grades.csv", encoding="utf-8-sig")))
    allowed = {"0", "1", "y", "n", "yes", "no"}
    bad = [g for g in grades if g["similar"].strip().lower() not in allowed]
    if bad:
        raise SystemExit(f"{len(bad)} rows still need a 1 (similar) or 0 (not), starting with {bad[0]['sketch']} image {bad[0]['image']}.")
    p = precision(grades, json.loads((out / "answer_key.json").read_text()), top)
    a, b = (np.array(list(p[m].values())) for m in METHODS)
    draws = np.random.default_rng(config.load()["seed"]).integers(0, len(a), (5000, len(a)))
    low, high = np.quantile((b - a)[draws].mean(1), [0.025, 0.975])
    for s in p["baseline"]:
        print(f"{s:36s} baseline {p['baseline'][s]:.1f}   encoder {p['encoder'][s]:.1f}")
    print(f"P@{top}: baseline {a.mean():.2f}, encoder {b.mean():.2f}, difference {(b - a).mean():+.2f} (95% interval {low:+.2f} to {high:+.2f})")
    print("Use the encoder." if low > 0 else "Keep the simple search. The encoder did not clearly beat it.")
