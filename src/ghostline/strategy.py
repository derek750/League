"""Discover movement patterns without using tactic labels, outcomes or identities."""

import json

import numpy as np
import polars as pl
import torch

from ghostline import config
from ghostline.behaviour_models import fit_centres
from ghostline.windows import folder

FEATURES = ("pit", "enemy", "cohesion", "displacement", "divergence")
DIRECTIONS = (("move away from the pit", "move toward the pit"),
              ("pull away from opponents", "close on opponents"),
              ("spread out", "group up"))


def movements(values, minimum):
    """One vector of mean displacements in map units per phase. No coverage features."""
    parts = []
    for name in FEATURES:
        x = values[name]
        count = np.isfinite(x).sum(-1)
        parts.append(np.divide(np.nansum(x, axis=-1), count,
                               out=np.full(count.shape, np.nan), where=count >= minimum))
    return np.stack(parts, axis=-1)


def describe(centres):
    """Describe prototypes after fitting. The words never determine membership."""
    directional = abs(centres[:, :3])
    local = centres[:, 3].argmin()
    labels = []
    for i, centre in enumerate(centres):
        strongest = np.argsort(-directional[i])
        words = [DIRECTIONS[j][int(centre[j] > 0)] for j in strongest]
        if i == local and directional[i].sum() < np.median(directional.sum(1)):
            labels.append("Local repositioning")
        elif words[:2] == ["group up", "close on opponents"]:
            labels.append("Converge while closing on opponents")
        elif words[:2] == ["close on opponents", "group up"]:
            labels.append("Advance on opponents together")
        else:
            labels.append(" and ".join(words[:2]).capitalize())
    # Two prototypes can differ in intensity even if their directions agree.
    duplicates = {name for name in labels if labels.count(name) > 1}
    for i, name in enumerate(labels):
        if name in duplicates:
            labels[i] = f"{name} (mean displacement {centres[i, 3]:.0f})"
    return labels


def fit(x, settings, seed):
    """Select the most compact training partition across several initialisations."""
    data = torch.from_numpy(x)
    if not len(data):
        raise ValueError("No training phases with sufficient player and enemy tracks")
    best, loss = None, float("inf")
    for attempt in range(settings["restarts"]):
        centres = fit_centres(data, settings, seed + attempt)
        cost = torch.cdist(data, centres).min(1).values.square().sum().item()
        if cost < loss:
            best, loss = centres.numpy(), cost
    return best[np.argsort(best[:, 1])]


def classify(x, active, centres):
    """Assign the nearest prototype, keeping unobserved or inactive phases unknown."""
    ok = active & np.isfinite(x).all(-1)
    ids = np.full(active.shape, -1, dtype=int)
    d = np.linalg.norm(x[ok, None] - centres, axis=-1)
    ids[ok] = d.argmin(1)
    return ids


def adjusted_rand(a, b):
    """Agreement of two partitions after accounting for chance and label permutations."""
    if len(a) < 2:
        return None

    def pairs(counts):
        return int((counts * (counts - 1)).sum()) / 2

    table = np.zeros((a.max() + 1, b.max() + 1), dtype=np.int64)
    np.add.at(table, (a, b), 1)
    left, right = pairs(table.sum(0)), pairs(table.sum(1))
    chance = left * right / (len(a) * (len(a) - 1) / 2)
    upper = (left + right) / 2
    return (pairs(table) - chance) / (upper - chance) if upper > chance else 1.0


def analyse(index, x, hidden, settings, seed):
    """Fit once per distinct phase. The last slot ends exactly with that phase."""
    visits = index["visits"].to_numpy()
    active = visits >= 0
    train = index["split"].to_numpy() == "train"
    valid = index["split"].to_numpy() == "validation"
    usable = active[:, -1] & np.isfinite(x[:, -1]).all(1)
    learn = x[train & usable, -1]
    centres = fit(learn, settings, seed)
    names = describe(centres)
    ids = classify(x, active, centres)
    before = ids[:, -1]
    after = classify(hidden[:, -1], active[:, -1], centres)
    check = usable & valid
    # Stress test on disjoint training games. Both fits classify the same validation movements.
    games, inverse = np.unique(index["game_id"].to_numpy()[train & usable], return_inverse=True)
    half = np.random.default_rng(seed).permutation(len(games)) % 2
    predictions = []
    for side in (0, 1):
        selected = half[inverse] == side
        if selected.any():
            refit = fit(learn[selected], settings, seed)
            predictions.append(classify(x[check, -1], active[check, -1], refit))
    report = {
        "features": FEATURES, "settings": settings, "seed": seed,
        "active_validation": int((valid & active[:, -1]).sum()), "classified_validation": int(check.sum()),
        "split_half_ari": adjusted_rand(*predictions) if len(predictions) == 2 else None,
        "strategies": [],
    }
    for i, name in enumerate(names):
        sample = valid & (before == i)
        report["strategies"].append({
            "id": i, "name": name, "centre": centres[i].tolist(),
            "validation_mean": x[sample, -1].mean(0).tolist() if sample.any() else None,
            "train": int((train & (before == i)).sum()), "validation": int(sample.sum()),
            "hidden_lost": int((sample & (after < 0)).sum()),
            "hidden_switched": int((sample & (after >= 0) & (after != i)).sum()),
        })
    return report, ids


def run(n):
    c = config.load()
    torch.set_num_threads(c["workers"])
    root, out = folder(n, "behaviour"), folder(n, "strategy")
    if not (root / "hidden_measurements.npz").exists():
        raise SystemExit("Run ghostline behaviour first with the same --series selection")
    index = pl.read_parquet(root / "windows.parquet")

    def load(name):
        with np.load(root / name) as data:
            return movements(data, c["behaviour"]["min_tracks"])

    x = load("measurements.npz")
    report, ids = analyse(index, x, load("hidden_measurements.npz"), c["strategy"], c["seed"])
    names = [s["name"] for s in report["strategies"]]
    phases = index.select("window", "game_id", "split", "side", "start_s", "end_s", "visits")
    phases = phases.with_columns(
        pl.Series("strategy_ids", ids),
        *[pl.Series(f"phase_{i+1}", [names[j] if j >= 0 else None for j in column])
          for i, column in enumerate(ids.T)],
    )
    phases.write_parquet(out / "windows.parquet")
    visits = index["visits"].to_numpy()[:, -1]
    sequence = phases.select(
        "window", "game_id", "split", "side", "end_s", strategy="phase_3",
        phase_s=pl.col("end_s") - c["behaviour"]["phase_s"],
    ).with_columns(
        pl.Series("approach", visits), pl.Series("strategy_id", ids[:, -1]),
        *[pl.Series(key, x[:, -1, i]).fill_nan(None) for i, key in enumerate(FEATURES)],
    ).filter(visits >= 0).sort("approach", "phase_s")
    sequence.write_parquet(out / "sequence.parquet")
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print(f"Validation phases: {report['classified_validation']}/{report['active_validation']}")
    for s in report["strategies"]:
        print(f"{s['id']}  {s['name']} ({s['validation']})")
    print(out / "report.json")
