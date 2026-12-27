"""Compare encoder versions on validation games. Saved apart from the encoder in use."""

import json
import time

import numpy as np
import polars as pl

from ghostline import config
from ghostline.encoder import Encoder, Mixed, fit, load_model, read_model
from ghostline.evaluate import fake_sketches, leaks, learned_search, load_part, rank_of, ranks, recall_table
from ghostline.search import Baseline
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
        np.save(out / f"{name}.npy", ranks(learned_search(trained(name, n), timeline, index), index, items))
        (out / name / "options.json").write_text(json.dumps(o | {"minutes": round(minutes, 1)}, indent=1))
        report(n)


def trained(name: str, n: int | None) -> Encoder:
    return read_model(folder(n, "trials") / name / "model.pt", versions()[name])


def mixes(name: str, n: int | None) -> None:
    """How much of the encoder to add to the simple search, on validation games."""
    timeline, index = load_part(n, "validation")
    items = fake_sketches(timeline, index, 500)
    simple, learned = Baseline(timeline, index), learned_search(trained(name, n), timeline, index)
    ks, weights = config.load()["evaluate"]["ks"], config.load()["trials"]["mix_weights"]
    everything, found = np.ones(len(index.row), bool), {w: [] for w in weights}
    for i in items:
        a, b = simple.costs(i["sketch"]), learned.costs(i["sketch"])
        for w in weights:
            found[w].append(rank_of(index.distinct(a + w * b, everything, max(ks)), index, i) or 10**6)
    for w, r in found.items():
        print(f"weight {w}: " + "  ".join(f"R@{k} {np.mean(np.array(r) <= k):.3f}" for k in ks), flush=True)


def final(name: str, n: int | None) -> None:
    """The one look at the test games, for the version chosen on validation games."""
    timeline, index = load_part(n, "test")
    items, model = fake_sketches(timeline, index, config.load()["evaluate"]["sketches"]), trained(name, n)
    simple, learned = Baseline(timeline, index), learned_search(model, timeline, index)
    methods = {"simple": simple, "first": learned_search(load_model(n), timeline, index), "new": learned, "mixed": Mixed(simple, learned, config.load()["trials"]["mix_weight"])}  # fmt: skip
    result = recall_table({m: ranks(search, index, items) for m, search in methods.items()}, index, items) | {"champion_probe": leaks(n, model)}
    (folder(n, "trials") / f"final_{name}.json").write_text(json.dumps(result, indent=1))
    with pl.Config(tbl_rows=20, tbl_cols=20, tbl_width_chars=220, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True):
        print(pl.DataFrame(result.pop("table")))
    print(json.dumps(result, indent=1))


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
