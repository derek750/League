"""A live view of the encoder trials, read from their logs. It never touches the training itself."""

import json
import subprocess
import time
from pathlib import Path

import numpy as np

from ghostline import config

WIDTH = 20


def parse(log: str) -> dict[str, list[dict]]:
    """The checks each version has passed so far, from what `ghostline trial` prints."""
    versions, current = {}, None
    for line in log.splitlines():
        if line.endswith(": training"):
            current = versions.setdefault(line.removesuffix(": training"), [])
            current.clear()  # started again
        elif line.startswith('{"step"') and current is not None:
            current.append(json.loads(line))
    return versions


def steps_now(checks: list[dict], quiet_s: float, total: int, every: int) -> tuple[int, float | None]:
    """Roughly how many steps are done, and the minutes left. Between checks it assumes a steady pace."""
    if not checks:
        return 0, None
    last, before = checks[-1], checks[-2] if len(checks) > 1 else {"step": 0, "seconds": 0}
    pace = (last["seconds"] - before["seconds"]) / (last["step"] - before["step"])
    step = min(last["step"] + int(min(quiet_s / max(pace, 1e-9), 0.95 * every)), total)
    return step, (total - step) * pace / 60


def lines(folder: Path, running: bool, now: float) -> list[str]:
    c = config.load()
    names, every = c["trials"]["versions"], c["encoder"]["check_every"]
    share = lambda name: f"{(np.load(folder / f'{name}.npy') <= 10).mean():.1%}" if (folder / f"{name}.npy").exists() else ""
    checks, quiet = {}, {}
    for log in sorted(folder.glob("run_*.txt"), key=lambda p: p.stat().st_mtime):
        for name, passed in parse(log.read_text(encoding="utf-8", errors="replace")).items():
            checks[name], quiet[name] = passed, now - log.stat().st_mtime

    out, done = [], 0
    for name in names:
        total, score = names[name].get("steps", c["trials"]["steps"]), share(name)
        step, left, note, quick = 0, None, "waiting", ""
        if score:
            step, note, done = total, "done", done + 1
        elif name in checks:
            step, left = steps_now(checks[name], quiet[name], total, every)
            if not running:
                note = "stopped"
            elif checks[name] and checks[name][-1]["step"] >= total:
                note = "scoring"
            else:
                note = f"training, about {max(1, round(left))} min left" if left is not None else f"training, first check at step {every}"
        if checks.get(name):
            quick = f"{max(x['top10'] for x in checks[name]):.1%}"
        bar = "█" * round(WIDTH * step / total)
        out.append(f"  {name:<26}{bar:░<{WIDTH}} {step:>6}/{total:<6} {quick:>7} {score:>8}   {note}")
    head = [
        f"Encoder trials: {done} of {len(names)} done        {time.strftime('%H:%M:%S', time.localtime(now))}", "",
        f"  {'version':<26}{'':<{WIDTH}} {'steps':>9}     {'quick':>7} {'score':>8}",
    ]  # fmt: skip
    simple = share("simple")
    return [
        *head, *out, "",
        f"  {'simple search':<26}{'':<{WIDTH}} {'':>13} {'':>7} {simple:>8}   the one to beat" if simple else "  The simple search is still being scored.", "",
        "  score  how often the right moment is in the top 10, over all validation games",
        "  quick  the same on a small, easier set, checked during training. Don't compare it with score",
    ]  # fmt: skip


def alive() -> bool:
    return subprocess.run(["pgrep", "-f", "ghostline trial"], capture_output=True).returncode == 0


def run(n: int | None, once: bool) -> None:
    folder = config.artifacts("trials" if n is None else f"trials_{n}")
    while True:
        view = "\n".join(lines(folder, running := alive(), time.time()))
        print(view if once else f"\033[2J\033[H{view}\n\n  Updates every 5 seconds. Ctrl+C closes this view, not the training.", flush=True)
        if once or not running:
            return
        try:
            time.sleep(5)
        except KeyboardInterrupt:
            return
