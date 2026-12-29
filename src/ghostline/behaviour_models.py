"""Compare movement representations and behaviour heads on held-out games.

These are offline probes. Agreement with automatic labels measures how well
the model reproduces those labels, not whether a coach would agree.
"""

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

CLASSES = {"pit": 3, "enemy": 3, "cohesion": 3, "tactic": 4}
HEADS = {"direct": ("tactic",), "multitask": ("pit", "enemy", "cohesion"), "joint": tuple(CLASSES)}


def score(actual: np.ndarray, predicted: np.ndarray, classes: int) -> dict:
    """Pool known phases across windows. Macro F1 averages classes present in validation."""
    known = actual >= 0
    if np.any((predicted[known] < 0) | (predicted[known] >= classes)):
        raise ValueError("Score abstentions separately from predicted classes")
    matrix = np.zeros((classes, classes), dtype=int)
    np.add.at(matrix, (actual[known], predicted[known]), 1)
    support, calls, hits = matrix.sum(1), matrix.sum(0), matrix.diagonal()
    f1 = 2 * hits / np.maximum(support + calls, 1)
    return {
        "coverage": float(known.mean()) if len(known) else None,
        "support": support.tolist(),
        "confusion": matrix.tolist(),
        "precision": (hits / np.maximum(calls, 1)).tolist(),
        "recall": (hits / np.maximum(support, 1)).tolist(),
        "f1": f1.tolist(),
        "macro_f1": float(f1[support > 0].mean()) if known.any() else None,
        "accuracy": float(hits.sum() / support.sum()) if known.any() else None,
    }


def fit_centres(fit, settings, seed):
    """K-means++ followed by Lloyd updates on training rows only."""
    rng = torch.Generator().manual_seed(seed)
    centres = [fit[torch.randint(len(fit), (), generator=rng)]]
    nearest = torch.full((len(fit),), torch.inf)
    for _ in range(1, min(settings["clusters"], len(fit))):
        nearest = torch.minimum(nearest, (fit - centres[-1]).square().sum(1))
        if nearest.max() == 0:
            break
        centres.append(fit[torch.multinomial(nearest, 1, generator=rng).item()])

    centres = torch.stack(centres)
    previous = None
    for _ in range(settings["cluster_steps"]):
        labels = torch.cdist(fit, centres).argmin(1)
        if previous is not None and torch.equal(previous, labels):
            break
        previous = labels
        counts = labels.bincount(minlength=len(centres))
        totals = torch.zeros_like(centres).index_add_(0, labels, fit)
        used = counts > 0
        centres[used] = totals[used] / counts[used, None]

    return centres


def _cluster(x, train, valid, settings, seed):
    """Seed and update centres on training rows only, then assign every row."""
    rows = torch.from_numpy(np.flatnonzero(train))
    centres = fit_centres(x[rows], settings, seed)
    distance, labels = torch.cdist(x, centres).min(1)
    representatives = []
    for i in range(len(centres)):
        members = rows[labels[rows] == i]
        representatives.append(int(members[distance[members].argmin()]) if len(members) else None)
    ids = labels.numpy()
    return {
        "train": np.bincount(ids[train], minlength=len(centres)).tolist(),
        "validation": np.bincount(ids[valid], minlength=len(centres)).tolist(),
        "representative": representatives,
    }, ids


def _classify(x, targets, train, tasks, settings, seed):
    """One shared layer, with separate logits for each task and phase in a window."""
    if not tasks:
        return {}
    torch.random.default_generator.manual_seed(seed)
    widths = [CLASSES[t] for t in tasks]
    shape = targets[tasks[0]].shape
    phases = shape[1] if len(shape) == 2 else 1
    model = nn.Sequential(
        nn.Linear(x.shape[1], settings["hidden"]), nn.ReLU(),
        nn.Linear(settings["hidden"], phases * sum(widths)), nn.Unflatten(1, (phases, sum(widths))),
    )
    optimiser = torch.optim.Adam(model.parameters(), lr=settings["learning_rate"])
    labelled = np.logical_or.reduce([targets[t] >= 0 for t in tasks])
    rows = np.flatnonzero(train & labelled.reshape(len(train), phases).any(1))
    y = [torch.tensor(targets[t][rows], dtype=torch.long) for t in tasks]
    # Temper class imbalance without giving a handful of rare examples the same total weight as holds.
    weights = [a[a >= 0].bincount(minlength=k).clamp_min(1).float().rsqrt() for a, k in zip(y, widths)]
    examples = x[rows]
    for _ in range(settings["epochs"]):
        for batch in torch.randperm(len(rows)).split(settings["batch_size"]):
            logits = model(examples[batch]).flatten(0, 1).split(widths, dim=1)
            losses = []
            for head, labels, weight in zip(logits, y, weights):
                truth = labels[batch].flatten()
                if (truth >= 0).any():
                    losses.append(F.cross_entropy(head, truth, weight=weight, ignore_index=-1))
            optimiser.zero_grad()
            torch.stack(losses).mean().backward()
            optimiser.step()

    with torch.no_grad():
        results = model(x).split(widths, dim=2)
    return {t: head.argmax(2).numpy().reshape(shape) for t, head in zip(tasks, results)}


def experiment(
    features: dict[str, np.ndarray], targets: dict[str, np.ndarray],
    train: np.ndarray, valid: np.ndarray, settings: dict, seed: int, *, predictions: dict | None = None,
) -> tuple[dict, dict[str, np.ndarray]]:
    """Return validation metrics and row-aligned cluster IDs. Optionally keep every prediction for review."""
    if train.dtype != bool or valid.dtype != bool or (train & valid).any() or not train.any():
        raise ValueError("Need disjoint train and validation masks with at least one training row")
    report, assignments = {"majority": {}}, {}

    def evaluate(prefix, task, calls):
        if predictions is not None:
            predictions[f"{prefix}_{task}"] = calls
        return score(targets[task][valid], calls[valid], CLASSES[task])

    shape = targets["pit"].shape
    if shape not in {(len(train),), (len(train), 3)}:
        raise ValueError("Need one or three phase labels per window")
    for task, k in CLASSES.items():
        y = targets[task]
        if y.shape != shape or np.any((y < -1) | (y >= k)):
            raise ValueError(f"Invalid {task} labels")
        training = y[train]
        counts = np.bincount(training[training >= 0], minlength=k)
        if counts.sum():
            report["majority"][task] = evaluate("majority", task, np.full(shape, counts.argmax()))
            report["majority"][task]["train_support"] = counts.tolist()

    with torch.random.fork_rng(devices=[]):
        for name, values in features.items():
            x = torch.as_tensor(values, dtype=torch.float32)
            if x.ndim != 2 or len(x) != len(train) or not x.isfinite().all():
                raise ValueError(f"Invalid {name} features")
            scale, mean = torch.std_mean(x[train], dim=0, correction=0)
            x = (x - mean) / scale.masked_fill(scale == 0, 1)
            clusters, assignments[name] = _cluster(x, train, valid, settings, seed)
            report[name] = {"clusters": clusters}
            for variant, heads in HEADS.items():
                tasks = [t for t in heads if t in report["majority"]]
                calls = _classify(x, targets, train, tasks, settings, seed)
                report[name][variant] = {t: evaluate(f"{name}_{variant}", t, pred) for t, pred in calls.items()}
    return report, assignments
