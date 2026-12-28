import json

import numpy as np

from ghostline import config, progress

CHECKS = [{"step": 500, "top10": 0.4, "seconds": 100}, {"step": 1000, "top10": 0.6, "seconds": 200}]
LOG = "a: training\n" + "\n".join(json.dumps(c) for c in CHECKS) + "\n┌──┐\nb: training\n"


def test_checks_go_to_the_version_that_was_training():
    assert progress.parse(LOG) == {"a": CHECKS, "b": []}


def test_a_restarted_version_forgets_its_old_checks():
    assert progress.parse(LOG + "a: training\n")["a"] == []


def test_steps_are_estimated_between_checks_but_never_pass_the_next_one():
    assert progress.steps_now(CHECKS, 50, 3000, 500) == (1250, 1750 * 0.2 / 60)
    assert progress.steps_now(CHECKS, 9999, 3000, 500)[0] == 1475
    assert progress.steps_now([], 50, 3000, 500) == (0, None)


def test_each_state_is_shown(tmp_path, monkeypatch):
    settings = {"trials": {"steps": 3000, "versions": {"a": {}, "b": {}, "c": {}, "d": {}}}, "encoder": {"check_every": 500}}
    monkeypatch.setattr(config, "load", lambda: settings)
    (tmp_path / "run_a.txt").write_text(LOG, encoding="utf-8")
    np.save(tmp_path / "simple.npy", np.array([1, 5, 99, 1]))
    np.save(tmp_path / "d.npy", np.array([1, 99, 99, 1]))
    now = (tmp_path / "run_a.txt").stat().st_mtime
    row = lambda running, name: next(x for x in progress.lines(tmp_path, running, now) if x.split()[:1] == [name])
    assert "about 7 min left" in row(True, "a") and "60.0%" in row(True, "a")
    assert "first check" in row(True, "b") and "waiting" in row(True, "c")
    assert "done" in row(True, "d") and "50.0%" in row(True, "d") and "75.0%" in row(True, "simple")
    assert "stopped" in row(False, "a") and "done" in row(False, "d")
