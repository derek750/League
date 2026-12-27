"""Run one function over many series, with progress and a stable result order."""

import sys
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor

from ghostline import config


def run_all(work: Callable[[dict], dict], rows: list[dict], label: str) -> list[dict]:
    started, results = time.time(), []
    # Big files first would skew progress, so keep input order and small chunks.
    with ProcessPoolExecutor(max_workers=config.load()["workers"]) as pool:
        for i, result in enumerate(pool.map(work, rows, chunksize=4), 1):
            results.append(result)
            if i % 100 == 0 or i == len(rows):
                print(f"{label}: {i}/{len(rows)} series, {time.time() - started:.0f}s", file=sys.stderr, flush=True)
    return results
