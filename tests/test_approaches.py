import json

import numpy as np
import pytest

from ghostline import approaches, config, gamestate
from ghostline.geometry import from_uv, to_uv
from ghostline.windows import MISSING, OBSERVED, Timeline

PIT = to_uv(9800, 4400)


def made_up(seconds: int) -> Timeline:
    """Everyone is seen, alive and far from the pit."""
    uv = np.zeros((seconds, 10, 2))
    uv[:] = to_uv(2000, 12000)
    return Timeline(uv, np.full((seconds, 10), OBSERVED, np.uint8), np.ones((seconds, 10), bool))


def at_pit(t: Timeline, seconds: slice, slots: slice) -> None:
    t.uv[seconds, slots] = PIT


def test_stretches_drops_brief_runs_and_joins_close_ones():
    flags = np.zeros(100, bool)
    flags[10:13] = flags[20:30] = flags[35:45] = flags[80:90] = True
    assert approaches.stretches(flags, min_length=5, merge=15) == [(20, 44), (80, 89)]


@pytest.mark.parametrize("side", [0, 1])
def test_three_players_of_either_side_make_an_approach(side):
    t = made_up(60)
    at_pit(t, slice(20, 30), slice(side * 5, side * 5 + 3))
    assert approaches.find(t, np.ones(60, bool), PIT) == [(side, 20, 29)]


def test_two_players_the_dead_the_unseen_and_no_dragon_do_not_count():
    soon = np.ones(60, bool)
    two = made_up(60)
    at_pit(two, slice(20, 30), slice(0, 2))
    dead = made_up(60)
    at_pit(dead, slice(20, 30), slice(0, 3))
    dead.alive[:, 0] = False
    unseen = made_up(60)
    at_pit(unseen, slice(20, 30), slice(0, 3))
    unseen.state[:, 0] = MISSING
    assert approaches.find(two, soon, PIT) == approaches.find(dead, soon, PIT) == approaches.find(unseen, soon, PIT) == []
    three = made_up(60)
    at_pit(three, slice(20, 30), slice(0, 3))
    assert approaches.find(three, ~soon, PIT) == []


def test_cell_says_distance_direction_dead_and_unknown():
    north = np.array(to_uv(9800, 5900))
    assert approaches.cell(north, OBSERVED, True, PIT) == "15N"
    assert approaches.cell(north, OBSERVED, False, PIT) == "dead"
    assert approaches.cell(north, MISSING, True, PIT) == "?"
    assert from_uv(*PIT) == pytest.approx((9800, 4400))


def test_describe_tells_it_from_the_labelled_side():
    t = made_up(60)
    at_pit(t, slice(20, 30), slice(5, 8))
    now = {"status": np.full(60, gamestate.ALIVE), "timer": np.zeros(60, int)}
    sides = {"B": 0, "R": 1, "b1": 0, "r1": 1}
    events = [
        {"clock_s": 25, "kind": "dragon", "team_id": "R", "target_id": None, "type": "team-killed-fireDrake"},
        {"clock_s": 26, "kind": "kill", "team_id": "B", "target_id": "r1", "type": "player-killed-player"},
    ]
    text = approaches.describe(t, now, events, sides, {"r1": "mid"}, PIT, 1, 20, 29)
    assert "US = red side" in text and "from +10s to +19s" in text
    assert "US took DRAGON" in text and "THEM killed US mid" in text
    assert "+12 | up | 0E 0E 0E" in text


def test_agreement_and_kappa():
    assert approaches.agreement(["stay", "turn"], ["stay", "turn"]) == (1.0, 1.0)
    same, kappa = approaches.agreement(["stay", "stay", "turn", "turn"], ["stay", "turn", "stay", "turn"])
    assert (same, kappa) == (0.5, 0.0)


def test_score_needs_every_label_and_a_third_opinion(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(approaches, "folder", lambda n, step: tmp_path)
    (tmp_path / "key.json").write_text(json.dumps({"e001": {}, "e002": {}}))
    for name, labels in (("pass_a", ["stay", "turn"]), ("pass_b", ["stay", "split"])):
        (tmp_path / name).mkdir()
        rows = [json.dumps({"id": f"e00{i}", "label": x}) for i, x in enumerate(labels, 1)]
        (tmp_path / name / "batch_1.jsonl").write_text("\n".join(rows))
    approaches.score(None)
    assert "1 disagreements still to settle" in capsys.readouterr().out
    (tmp_path / "settled").mkdir()
    (tmp_path / "settled" / "s.jsonl").write_text('{"id": "e002", "label": "split"}')
    approaches.score(None)
    assert json.loads((tmp_path / "labels.json").read_text()) == {"e001": "stay", "e002": "split"}


def test_bad_or_repeated_labels_are_refused(tmp_path):
    (tmp_path / "a.jsonl").write_text('{"id": "e001", "label": "bait"}')
    with pytest.raises(ValueError, match="unknown label"):
        approaches.read_labels(tmp_path)
    (tmp_path / "a.jsonl").write_text('{"id": "e001", "label": "stay"}\n{"id": "e001", "label": "stay"}')
    with pytest.raises(ValueError, match="twice"):
        approaches.read_labels(tmp_path)


def test_settings_are_present():
    assert config.load()["approaches"]["players"] == 3
