"""Settings and locations. Everything tunable lives in config.toml."""

import csv
import os
import tomllib
from collections import defaultdict
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@cache
def load() -> dict:
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


def artifacts(*parts: str) -> Path:
    path = ROOT.joinpath(load()["artifacts"], *parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _env_file_value(name: str) -> str | None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip("\"'")
    return None


def setting(name: str) -> str | None:
    """From the environment, or else from the .env file at the repo root."""
    return os.environ.get(name) or _env_file_value(name) or None


def data_dir() -> Path:
    name = "STL_DATA_DIR"
    value = setting(name) or "../stl-hackathon-2026-grid-starter"
    path = (ROOT / value).resolve()
    if not (path / "lol" / "series.csv").exists():
        raise SystemExit(
            f"No League data found at {path}.\n"
            f"Set {name} to your clone of stl-hackathon-2026-grid-starter, "
            "in the environment or in a .env file at the repo root."
        )
    return path


def read_table(relative: str) -> list[dict]:
    """Rows of one of the dataset's CSV files, League of Legends only."""
    with open(data_dir() / relative, encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("title", "lol") == "lol"]


def pick_series(n: int | None) -> list[dict]:
    """All series, or n of them spread evenly over events (so over leagues and years)."""
    rows = read_table("lol/series.csv")
    if n is None or n >= len(rows):
        return rows
    by_event = defaultdict(list)
    for r in rows:
        by_event[r["event"]].append(r)
    picked, depth = [], 1
    while len(picked) < n:
        for group in by_event.values():
            # Middle of the event first, then further out.
            i = (len(group) // 2 + (depth // 2) * (-1) ** depth) % len(group)
            if group[i] not in picked and len(picked) < n:
                picked.append(group[i])
        depth += 1
    return picked
