"""Compare encoder versions on validation games. Saved apart from the encoder in use."""

import json
import time

import numpy as np
import polars as pl

from ghostline import config, sketch as sk
from ghostline.encoder import Encoder, Mixed, fit, load_model, read_model
from ghostline.evaluate import champion_lift, fake_sketches, leaks, learned_search, load_part, rank_of, ranks, recall_table, with_length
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


def searches(name: str, n: int | None, timeline, index) -> dict:
    """The simple search, one version, and the two mixed."""
    simple, learned = Baseline(timeline, index), learned_search(trained(name, n), timeline, index)
    return {SIMPLE: simple, "new": learned, "mixed": Mixed(simple, learned, config.load()["trials"]["mix_weight"])}


def all_games(name: str, n: int | None) -> None:
    """How long each search takes over every game, and whether it favours busy champions."""
    def choose(timeline, index):
        found, drawn = searches(name, n, timeline, index), [sk.load(p) for p in sorted((config.ROOT / "sketches").glob("*.json"))]
        for key, search in found.items():
            search.costs(drawn[0])  # the first search is slower while the graphics chip warms up
            took = []
            for s in drawn:
                started = time.perf_counter()
                index.distinct(search.costs(s), index.allowed(s), 10)
                took.append(time.perf_counter() - started)
            print(f"{key:<8} median {np.median(took):.2f} s, slowest {max(took):.2f} s over {len(index.row)} windows", flush=True)
        return found

    print(json.dumps({"busy_champion_lift": champion_lift(n, choose)}))


def _together(name: str, n: int | None, split: str):
    """Ranks for the simple search, one version, and mixes of the two, working out each cost once."""
    timeline, index = load_part(n, split)
    simple, learned = Baseline(timeline, index), learned_search(trained(name, n), timeline, index)
    everything, ks = np.ones(len(index.row), bool), config.load()["evaluate"]["ks"]

    def ranked(items: list[dict], weights: list[float]) -> dict[str, np.ndarray]:
        found = {k: [] for k in (SIMPLE, "new", *weights)}
        for i in items:
            a, b = simple.costs(i["sketch"]), learned.costs(i["sketch"])
            for key, cost in {SIMPLE: a, "new": b, **{w: a + w * b for w in weights}}.items():
                found[key].append(rank_of(index.distinct(cost, everything, max(ks)), index, i) or 10**6)
        return {k: np.array(r) for k, r in found.items()}

    return timeline, index, ranked


def _line(label: str, r: np.ndarray) -> str:
    return f"{label:<16}" + "  ".join(f"R@{k} {np.mean(r <= k):.3f}" for k in config.load()["evaluate"]["ks"])


def mixes(name: str, n: int | None) -> None:
    """How much of the encoder to add to the simple search, on validation games."""
    timeline, index, ranked = _together(name, n, "validation")
    for key, r in ranked(fake_sketches(timeline, index, 500), config.load()["trials"]["mix_weights"]).items():
        print(_line(str(key), r), flush=True)


def lengths(name: str, n: int | None) -> None:
    """How each search copes when the sketch has the wrong length, on validation games."""
    c = config.load()["trials"]
    timeline, index, ranked = _together(name, n, "validation")
    items = fake_sketches(timeline, index, 300)
    for f in (1.0, *c["lengths"]):
        for key, r in ranked([with_length(i, f) for i in items], [c["mix_weight"]]).items():
            print(f"x{f:<5}" + _line("mixed" if key == c["mix_weight"] else str(key), r), flush=True)


def final(name: str, n: int | None) -> None:
    """The one look at the test games, for the version chosen on validation games."""
    c = config.load()["trials"]
    timeline, index, ranked = _together(name, n, "test")
    items = fake_sketches(timeline, index, config.load()["evaluate"]["sketches"])
    named = lambda found: {"mixed" if k == c["mix_weight"] else k: r for k, r in found.items()}
    found = named(ranked(items, [c["mix_weight"]]))
    found["first"] = ranks(learned_search(load_model(n), timeline, index), index, items)
    result = recall_table(found, index, items)
    result["wrong_length_R@10"] = {}
    for f in c["lengths"]:
        wrong = named(ranked([with_length(i, f) for i in items[:500]], [c["mix_weight"]]))
        result["wrong_length_R@10"][f"x{f}"] = {k: round(float((r <= 10).mean()), 3) for k, r in wrong.items()}
    result["champion_probe"] = leaks(n, trained(name, n))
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
