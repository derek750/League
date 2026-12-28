"""Blind grading: do the results look like the same kind of play? Only a person can say."""

import csv
import json
import random
import shutil
from pathlib import Path

import numpy as np

from ghostline import config, render, sketch as sk, trials
from ghostline.evaluate import load_part
from ghostline.windows import folder

METHODS = (trials.SIMPLE, "mixed")
OURS = ("grades.csv", "answer_key.json")


def _replaceable(old: Path) -> None:
    """Stop if the folder holds grades, or anything this command didn't make."""
    sheet = old / "grades.csv"
    if sheet.exists() and any(r["similar"].strip() for r in csv.DictReader(open(sheet, encoding="utf-8-sig"))):
        raise SystemExit(f"{sheet} already has grades in it. Move it away first.")
    other = [p for p in old.rglob("*") if p.is_file() and p.suffix != ".png" and p.name not in OURS]
    if other:
        raise SystemExit(f"{other[0]} isn't part of a grading pack. Move it away first.")


def pack(n: int | None) -> None:
    """Top results of the simple search and the mix on test games, mixed up and unlabelled."""
    final, out, top = folder(n, "grading"), folder(n, "grading_new"), config.load()["evaluate"]["grade_top"]
    _replaceable(final)
    _replaceable(out)
    timeline, index = load_part(n, "test")
    searches = trials.searches(config.load()["trials"]["chosen"], n, timeline, index)
    rng, length = random.Random(config.load()["seed"]), config.load()["windows"]["length_s"]
    rows, key = [], []
    for path in sorted((config.ROOT / "sketches").glob("*.json")):
        s = sk.load(path)
        moments: list[dict] = []
        for name in METHODS:
            for rank, h in enumerate(index.distinct(searches[name].costs(s), index.allowed(s), top), 1):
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
    shutil.rmtree(final)  # checked above: no grades, nothing but old images
    out.rename(final)
    print(f"{len(rows)} moments to grade over {len({r['sketch'] for r in rows})} sketches, in {final.relative_to(config.ROOT)}")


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
    simple, mixed = (np.array(list(p[m].values())) for m in METHODS)
    draws = np.random.default_rng(config.load()["seed"]).integers(0, len(simple), (5000, len(simple)))
    low, high = np.quantile((mixed - simple)[draws].mean(1), [0.025, 0.975])
    for s in p[METHODS[0]]:
        print(f"{s:36s} simple {p[METHODS[0]][s]:.1f}   mixed {p[METHODS[1]][s]:.1f}")
    print(f"P@{top}: simple {simple.mean():.2f}, mixed {mixed.mean():.2f}, difference {(mixed - simple).mean():+.2f} (95% interval {low:+.2f} to {high:+.2f})")
    print("Use the mix." if low > 0 else "Keep the simple search. The mix did not clearly beat it.")
