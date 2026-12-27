"""Compare encoder versions on validation games. Saved apart from the encoder in use."""

import json
import time

import numpy as np
import polars as pl

from ghostline import config
from ghostline.encoder import Learned, embed_windows, fit, read_model
from ghostline.evaluate import fake_sketches, load_part, ranks
from ghostline.search import Baseline, device
from ghostline.tokens import Tokenizer
from ghostline.windows import folder

SIMPLE = "simple"


def versions() -> dict[str, dict]:
    c = config.load()
    return {name: c["encoder"] | {"steps": c["trials"]["steps"]} | change for name, change in c["trials"]["versions"].items()}


def run(names: list[str], n: int | None) -> None:
    """Train and score the named versions, or all that have no result yet."""
    known, out = versions(), folder(n, "trials")
    if wrong := set(names) - set(known):
        raise SystemExit(f"Unknown version {', '.join(sorted(wrong))}. Choose from {', '.join(known)}.")
    timeline, index = load_part(n, "validation")
    items = fake_sketches(timeline, index, config.load()["trials"]["sketches"])
    if not (out / f"{SIMPLE}.npy").exists():
        np.save(out / f"{SIMPLE}.npy", ranks(Baseline(timeline, index), index, items))
    for name in names or [v for v in known if not (out / f"{v}.npy").exists()]:
        o, started = known[name], time.time()
        (out / name).mkdir(exist_ok=True)
        print(f"{name}: training", flush=True)
        fit(o, n, out / name, o["steps"] if n is None else o["sample_steps"])
        minutes = (time.time() - started) / 60
        model = read_model(out / name / "model.pt", o)
        learned = Learned(model, embed_windows(model, Tokenizer(timeline, device(), o), index.row))
        np.save(out / f"{name}.npy", ranks(learned, index, items))
        (out / name / "options.json").write_text(json.dumps(o | {"minutes": round(minutes, 1)}, indent=1))
        report(n)


def report(n: int | None) -> None:
    """Every version so far, against the simple search on the same sketches."""
    out, ks = folder(n, "trials"), config.load()["evaluate"]["ks"]
    simple = np.load(out / f"{SIMPLE}.npy")
    draws = np.random.default_rng(config.load()["seed"]).integers(0, len(simple), (2000, len(simple)))
    rows = [{"version": SIMPLE, **{f"R@{k}": round(float((simple <= k).mean()), 3) for k in ks}, "R@10 gap": None, "95%": ""}]
    for name in versions():
        if (out / f"{name}.npy").exists():
            r = np.load(out / f"{name}.npy")
            gap = (r <= 10).astype(float) - (simple <= 10)
            low, high = np.quantile(gap[draws].mean(1), [0.025, 0.975])
            rows.append({"version": name, **{f"R@{k}": round(float((r <= k).mean()), 3) for k in ks}, "R@10 gap": round(float(gap.mean()), 3), "95%": f"{low:+.3f} to {high:+.3f}"})
    with pl.Config(tbl_rows=30, tbl_width_chars=160, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True):
        print(pl.DataFrame(rows), flush=True)
