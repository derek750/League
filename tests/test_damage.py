"""Learning who hurt whom from running totals, on made-up games."""

import numpy as np
import polars as pl
import pytest
import torch
from test_story import LENGTH, PAD, PIT, world

from ghostline import damage as dm

NONE = pl.DataFrame(schema={"row": pl.Int64, "kind": pl.String, "slot": pl.Int64, "u": pl.Float64, "v": pl.Float64})
COL = {name: i for i, name in enumerate(dm.NAMES)}


def acts(*rows):
    return pl.DataFrame(list(rows), schema=NONE.schema, orient="row")


def test_damage_between_snapshots_follows_corrections():
    totals = pl.DataFrame([("a", 100, "p", 500.0), ("a", 300, "p", 900.0), ("a", 300, "p", 800.0), ("a", 305, "p", 810.0),
                           ("a", 500, "p", 700.0), ("a", 700, "p", 1000.0), ("a", 9999, "p", 5000.0)], orient="row",
                          schema=["game_id", "clock_s", "player_id", "taken"])  # fmt: skip
    games = pl.DataFrame({"game_id": ["a"], "offset": [1000], "duration_s": [2000], "split": ["train"]})
    people = pl.DataFrame({"game_id": ["a"], "player_id": ["p"], "slot": [3]})
    # The last word at 300 counts. 305 is too soon after it, 500 went down, and 9999 is after the game.
    assert dm.between(totals, games, people).rows() == [("train", 3, 300.0, 1100, 1300), ("train", 3, 300.0, 1500, 1700)]


def test_features_see_who_is_near_and_what_was_used():
    stories = world(walks=[("a", 0, [1], 200, 400, PIT), ("a", 1, [2], 200, 400, PIT)])
    x = dm.features(stories.timeline, stories.states, acts((300, "ultimate", 1, None, None), (320, "kill", 7, *PIT)))
    now, later = x[290 // 5], x[100 // 5]
    assert now[1, COL["enemy_1"]] == 1 and later[1, COL["enemy_1"]] == 0
    assert now[1, COL["ultimate_self_before"]] > 0 and now[7, COL["ultimate_enemy_before"]] > 0 and now[0, COL["ultimate_ally_before"]] < 0.1
    assert x[305 // 5][7, COL["death_self_before"]] > 0 and x[325 // 5][1, COL["death_enemy_after"]] > 0
    assert not x[250 // 5][:, len(dm.OWN) + 3 :].any()


def test_an_ultimate_used_every_few_seconds_says_less_each_time():
    stories = world()
    once = dm.features(stories.timeline, stories.states, acts((500, "ultimate", 1, None, None)))
    often = dm.features(stories.timeline, stories.states, acts(*[(r, "ultimate", 1, None, None) for r in range(100, 900, 8)]))
    at = COL["ultimate_self_after"]
    assert often[500 // 5, 1, at] < once[500 // 5, 1, at]


def test_both_teams_are_read_the_same_way():
    """Blue's view of a moment is red's view of the mirrored one."""
    from ghostline.geometry import mirror_uv

    a = world(walks=[("a", 0, [1], 200, 400, PIT), ("a", 1, [2], 200, 400, (0.6, 0.4))])
    b = world(walks=[("a", 1, [1], 200, 400, mirror_uv(*PIT)), ("a", 0, [2], 200, 400, mirror_uv(0.6, 0.4))])
    xa, xb = (dm.features(s.timeline, s.states, NONE) for s in (a, b))
    assert xa[60, 1] == pytest.approx(xb[60, 6], abs=2e-3) and xa[60, 7] == pytest.approx(xb[60, 2], abs=2e-3)


def test_it_learns_when_the_damage_was_taken_from_totals_alone():
    """Players lose 200 a step to enemies next to them and 20 a step to the jungle. Only sums over 40 steps are shown."""
    rng = np.random.default_rng(0)
    steps = 6000
    x = np.zeros((steps, 10, len(dm.NAMES)), np.float16)
    close = np.repeat(rng.random((steps // 10, 10)) < 0.2, 10, 0)
    x[..., COL["alive"]], x[..., COL["enemy_1"]] = 1, close
    truth = 200.0 * close + 20
    first = np.arange(0, steps - 40, 40)
    rows = [("validation" if f % 400 == 0 else "train", s, float(truth[f + 1 : f + 41, s].sum()), int(f * 5), int((f + 40) * 5)) for f in first for s in range(10)]
    parts = pl.DataFrame(rows, orient="row", schema=["split", "slot", "taken", "first", "last"])
    model, scores = dm.learn(torch.from_numpy(x), parts, 150, 0)
    guess = dm.from_enemies(model, x)
    assert scores[-1] > 0.9
    assert guess[close].mean() == pytest.approx(200, rel=0.2) and guess[~close].max() < 1  # none of the jungle's


def test_damage_around_a_place_fades_with_distance():
    uv, took = np.zeros((4, 10, 2), np.float16), np.zeros((4, 10), np.float32)
    uv[:, 0], uv[:, 1] = PIT, (PIT[0] + 0.15, PIT[1])
    took[1, 0], took[2, 1], took[3, 2] = 100, 100, 100  # the last one is in a corner
    assert np.diff(dm.Hurt(took, uv).around(*PIT, 0.3)) == pytest.approx([0, 100, 75, 0], abs=0.5)


def test_games_never_leak_into_each_other():
    stories = world(hidden=[("b", 0, 50)])
    where, unseen = dm.places(stories.timeline, stories.states.alive[:, 0] != -1)
    assert unseen[(LENGTH + PAD + 25) // 5].min() > 20 and np.isfinite(where).all()
