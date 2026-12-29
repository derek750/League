"""Offline comparisons of geometry and frozen player vectors on identical search windows."""

import hashlib
import json
from pathlib import Path

import numpy as np
import polars as pl
import torch

from ghostline import config
from ghostline.behaviour_data import NAMES
from ghostline.behaviour_encoder import checkpoint_path, encode
from ghostline.behaviour_models import experiment, score
from ghostline.windows import folder


def geometry(values, alive_count):
    """Retain role order, phase order and missingness. Never supply outcome or label columns."""
    parts = [alive_count]
    for key in ("pit", "enemy", "spread", "cohesion", "start_distance", "end_distance",
                "involved", "known", "observed"):
        x = values[key]
        parts.append(np.nan_to_num(x).reshape(len(x), -1))
        if np.issubdtype(x.dtype, np.floating) and key not in ("known", "observed"):
            parts.append(np.isfinite(x).reshape(len(x), -1))
    return np.column_stack(parts).astype(np.float32)


def profiles(values, ids, train):
    """Check what each cluster separates, including observation density."""
    result = []
    for c in range(int(ids.max()) + 1):
        members = train & (ids == c)
        stats = {}
        for key in ("pit", "enemy", "cohesion", "spread", "known", "observed"):
            phases = values[key][members].transpose(1, 0, 2)
            stats[key] = [
                round(float(np.nanmean(x)), 3) if np.isfinite(x).any() else None for x in phases
            ]
        result.append(stats)
    return result


def sequence(index, keep, usable, predictions, targets):
    """Use only the last phase for a timeline. Each phase then has one context ending with it."""
    visits = index["visits"].to_numpy()[:, -1]
    data = {
        "approach": visits,
        "phase_s": index["end_s"].to_numpy() - config.load()["behaviour"]["phase_s"],
        "usable": usable[:, -1],
    }
    metrics = {}
    valid = index["split"].to_numpy()[keep] == "validation"
    for name, calls in predictions.items():
        task = name.split("_")[-1]
        truth = targets[task][valid, -1]
        metrics[name] = score(truth, calls[valid, -1], len(NAMES[task]))
        column = np.full(len(index), -1, dtype=np.int8)
        column[keep] = calls[:, -1]
        data[name] = column
    for task, labels in targets.items():
        column = np.full(len(index), -1, dtype=np.int8)
        column[keep] = labels[:, -1]
        data[f"rules_{task}"] = column
    ordered = index.select("window", "game_id", "side", "split", "end_s").with_columns(
        *[pl.Series(name, column) for name, column in data.items()]
    ).filter(visits >= 0).sort("approach", "phase_s")
    return ordered, metrics


def run(n: int | None, checkpoint: Path | None, geometry_only: bool):
    settings, seed = config.load()["behaviour"], config.load()["seed"]
    torch.set_num_threads(config.load()["workers"])
    root = folder(n, "behaviour")
    if not (root / "windows.parquet").exists():
        raise SystemExit("Run ghostline behaviour with the same series selection first")
    checkpoint = checkpoint or checkpoint_path(n)
    if not geometry_only and not checkpoint.is_file():
        raise SystemExit(f"Missing {checkpoint}. Supply --checkpoint or choose --geometry-only.")
    index = pl.read_parquet(root / "windows.parquet")
    values = dict(np.load(root / "measurements.npz"))
    active = index["visits"].to_numpy() >= 0
    usable = active & (np.isfinite(values["pit"]).sum(2) >= settings["min_tracks"])
    keep = usable.any(1)
    selected = index.filter(keep)
    train, valid = [(selected["split"] == part).to_numpy() for part in ("train", "validation")]
    if not train.any() or not valid.any():
        raise SystemExit("Need usable dragon windows from both train and validation games")
    values = {k: v[keep] for k, v in values.items()}
    features = {"geometry": geometry(values, selected["alive_count"].to_numpy())}
    targets = {key: v[keep] for key, v in np.load(root / "weak.npz").items()}
    out = root / ("geometry" if geometry_only else "comparison")
    out.mkdir(exist_ok=True)
    weights = None
    if not geometry_only:
        weights = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
        z = encode(folder(n, "windows"), selected["row"].to_numpy(), selected["side"].to_numpy(), checkpoint)
        features["encoder"] = np.column_stack((z.reshape(len(z), -1), z.any(2)))
        features["combined"] = np.column_stack((features["geometry"], features["encoder"]))
    predictions = {}
    report, clusters = experiment(features, targets, train, valid, settings, seed, predictions=predictions)
    for name, ids in clusters.items():
        report[name]["clusters"]["train_means"] = profiles(values, ids, train)
    for calls in predictions.values():
        calls[~usable[keep]] = -1
    ordered, report["last_phase"] = sequence(index, keep, usable, predictions, targets)
    ordered.write_parquet(out / "sequence.parquet")
    report["inputs"] = {
        "checkpoint": None if geometry_only else str(checkpoint), "sha256": weights,
        "classes": NAMES, "seed": seed, "settings": settings, "windows": len(index),
        "train": int(train.sum()), "validation": int(valid.sum()),
        "active_phases": int(active.sum()), "usable_phases": int(usable.sum()),
    }
    selected.with_columns(
        pl.Series("usable", usable[keep]), *[pl.Series(k, x) for k, x in clusters.items()]
    ).write_parquet(out / "assignments.parquet")
    np.savez_compressed(out / "predictions.npz", **predictions, rules_tactic=targets["tactic"])
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(f"{len(selected)} usable team windows. Validation agreement with weak labels only.")
    for name in features:
        for variant in ("direct", "joint"):
            result = report[name][variant].get("tactic", {})
            print(name, variant, "macro F1", result.get("macro_f1"), "support", result.get("support"))
    print(out / "report.json")
