"""Blind review on validation games, with separate random and targeted scores."""

import hashlib
import json
from pathlib import Path

import numpy as np
import polars as pl

from ghostline import config
from ghostline.behaviour_data import NAMES
from ghostline.behaviour_models import score
from ghostline.behaviour_review import write_page
from ghostline.windows import Timeline, folder


def sample(index, labels, size, seed):
    """Take at most one window per game. Keep targeted sampling out of the random scores."""
    rng = np.random.default_rng(seed)
    valid = rng.permutation(np.flatnonzero(index["split"].to_numpy() == "validation"))
    games = index["game_id"].to_list()
    picked, seen = {}, set()

    def take(rows, target, group):
        for i in rows:
            if len(picked) >= target:
                break
            if games[i] not in seen:
                seen.add(games[i])
                picked[int(i)] = group

    take(valid, size // 2, "random")
    # Cover each minority rule, then diversify the remaining choices by cluster.
    for k in range(1, 4):
        take(valid[(labels[valid] == k).any(1)], len(picked) + size // 8, "targeted")
    cluster = index["geometry"].to_numpy()
    for c in np.unique(cluster[valid]):
        if len(picked) >= size:
            break
        take(valid[cluster[valid] == c], len(picked) + 1, "targeted")
    take(valid, size, "targeted")
    return {int(i): picked[int(i)] for i in rng.permutation(list(picked))}


def pack(n, geometry_only):
    out = folder(n, "behaviour") / ("geometry" if geometry_only else "comparison")
    if not (out / "assignments.parquet").exists():
        raise SystemExit("Run the matching behaviour-trial first")
    index = pl.read_parquet(out / "assignments.parquet")
    calls = dict(np.load(out / "predictions.npz"))
    chosen = sample(index, calls["rules_tactic"], config.load()["behaviour"]["review_size"], config.load()["seed"])
    rows = list(chosen)
    subset = index[rows]
    keys = [hashlib.sha256(f"{game}/{start}/{side}".encode()).hexdigest()[:12]
            for game, start, side in subset.select("game_id", "start_s", "side").iter_rows()]
    review = out / "review"
    review.mkdir(exist_ok=True)
    write_page(review / "index.html", Timeline.load(folder(n, "windows")),
               subset["row"].to_list(), subset["side"].to_list(), keys, subset["usable"].to_numpy())
    # Snapshot the paired predictions. Subsequent model runs cannot change this answer key.
    np.savez_compressed(review / "key.npz", ids=keys, group=list(chosen.values()),
                        usable=subset["usable"].to_numpy(),
                        **{k: x[rows] for k, x in calls.items() if k.endswith("_tactic")})
    print(f"{len(rows)} validation games. Open {review / 'index.html'} locally.")


def compare(answers, key):
    ids = key["ids"].tolist()
    if not isinstance(answers, dict) or set(answers) != set(ids):
        raise ValueError("Answer IDs must exactly match this review pack")
    allowed = NAMES["tactic"] + ("unclear", "other")
    truth = []
    for i, use in zip(ids, key["usable"], strict=True):
        row = answers[i]
        if not isinstance(row, list) or len(row) != 3 or any(
            x not in allowed for x, active in zip(row, use) if active or x is not None
        ):
            raise ValueError(f"Missing or invalid tactic labels for {i}")
        truth.append([allowed.index(x) if x is not None else -1 for x in row])
    truth = np.asarray(truth)
    report = {}
    for group in ("random", "targeted"):
        mask = (key["group"] == group)[:, None] & key["usable"]
        actual = truth[mask]
        counts = np.bincount(actual, minlength=len(allowed))
        results = {"human": dict(zip(allowed, counts.tolist())), "models": {}}
        for name, predictions in key.items():
            if not name.endswith("_tactic"):
                continue
            calls = predictions[mask]
            known = actual < 4
            covered = known & (calls >= 0)
            metrics = score(actual[covered], calls[covered], 4)
            metrics["coverage"] = float(covered.sum() / known.sum()) if known.any() else None
            common = covered & (key["rules_tactic"][mask] >= 0)
            metrics["on_rule_cases"] = score(actual[common], calls[common], 4)
            results["models"][name] = metrics
        report[group] = results
    return report


def grade(n, geometry_only, answers: Path):
    review = folder(n, "behaviour") / ("geometry" if geometry_only else "comparison") / "review"
    with np.load(review / "key.npz") as key:
        report = compare(json.loads(answers.read_text(encoding="utf-8")), key)
    (review / "scores.json").write_text(json.dumps(report, indent=2))
    print(review / "scores.json")
