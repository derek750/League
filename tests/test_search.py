from itertools import permutations

import numpy as np
import polars as pl
import pytest

from ghostline import sketch as sk
from ghostline.geometry import mirror_uv
from ghostline.search import Baseline, Index
from ghostline.windows import MISSING, OBSERVED, Timeline

ROWS = 400


@pytest.fixture
def world():
    """Two made-up games of 200 seconds with everyone wandering at random."""
    rng = np.random.default_rng(1)
    walk = np.cumsum(rng.normal(0, 0.01, (ROWS, 10, 2)), 0) + rng.uniform(0.3, 0.7, (1, 10, 2))
    timeline = Timeline(np.clip(walk, 0, 1).astype(np.float16), np.full((ROWS, 10), OBSERVED, np.uint8), np.ones((ROWS, 10), bool))
    starts = [0, 30, 60, 90, 120] * 2
    windows = pl.DataFrame({
        "row": [s + 200 * (i >= 5) for i, s in enumerate(starts)], "start_s": starts,
        "game_id": ["a"] * 5 + ["b"] * 5, "contains": [["kill"]] + [[]] * 9,
    })  # fmt: skip
    return timeline, Index(windows)


def exact(timeline, row, view, roles=True, seconds=30):
    """A perfect sketch of all ten players, as seen from one side."""
    players = []
    for team in (0, 1):
        for role in range(5):
            at = [timeline.uv[row + t, sk.slot(view, team, role)].astype(float) for t in (0, seconds)]
            at = [mirror_uv(*p) if view else tuple(p) for p in at]
            players.append(sk.Drawn(team, [(0, *at[0]), (seconds, *at[1])], role if roles else None))
    return sk.Sketch("exact", players, seconds)


@pytest.mark.parametrize("view", [0, 1])
@pytest.mark.parametrize("roles", [True, False])
def test_an_exact_sketch_finds_its_own_window_first(world, view, roles):
    timeline, index = world
    s = exact(timeline, 260, view, roles)
    best = index.distinct(Baseline(timeline, index).costs(s), index.allowed(s), 3)[0]
    assert (index.row[best.window], best.view) == (260, view)
    assert best.score < 0.01


def test_unlabelled_players_get_the_best_roles(world):
    timeline, index = world
    b = Baseline(timeline, index)
    b.s = {**b.s, "speeds": [1.0], "time_slack_s": 0}
    s = sk.Sketch("two", [sk.Drawn(0, [(0, 0.4, 0.4)]), sk.Drawn(0, [(0, 0.6, 0.6)])], 30)
    d = lambda role, spot: min(np.hypot(*(timeline.uv[:, role].astype(float) - spot).T)[100], b.s["d_max"])
    expected = min((d(i, (0.4, 0.4)) + d(j, (0.6, 0.6))) / 2 for i, j in permutations(range(5), 2))
    points = {(p, 0, r): b.point_cost(r, s.players[p].points[0][1:]) for p in (0, 1) for r in range(5)}
    assert float(b._play(s, points, 1.0)[100]) == pytest.approx(expected, abs=1e-3)


def test_nobody_seen_costs_the_missing_share_not_a_distance(world):
    timeline, index = world
    timeline.state[:, 2] = MISSING
    b = Baseline(timeline, index)
    s = sk.Sketch("mid only", [sk.Drawn(0, [(0, 0.5, 0.5), (10, 0.5, 0.5)], 2)], 10)
    assert np.allclose(b.costs(s)[0], b.s["missing_cost"])


def test_a_dead_player_does_not_match(world):
    timeline, index = world
    timeline.uv[:, 2], timeline.alive[:, 2] = 0.5, False
    b = Baseline(timeline, index)
    s = sk.Sketch("mid only", [sk.Drawn(0, [(0, 0.5, 0.5), (10, 0.5, 0.5)], 2)], 10)
    assert np.allclose(b.costs(s)[0], b.s["d_max"])


def test_hits_are_distinct_moments_and_respect_filters(world):
    _, index = world
    costs = np.zeros((2, 10))
    every = index.distinct(costs, np.ones(10, bool), 10)
    assert sorted((index.game[h.window], index.start[h.window]) for h in every) == [(g, t) for g in (0, 1) for t in (0, 60, 120)]
    s = sk.Sketch("s", [], 10, clock=(20, 70))
    assert index.start[index.allowed(s)].tolist() == [30, 60, 30, 60]
    assert index.allowed(sk.Sketch("s", [], 10, contains=["kill"])).sum() == 1


def test_sketch_files_are_checked():
    one = {"role": "mid", "path": [[0.5, 0.5]]}
    s = sk.parse({"us": [one], "clock": ["5:00", "14:30"]})
    assert s.clock == (300, 870) and len(s.players[0].points) == 2
    for bad in ({}, {"us": [one, one]}, {"us": [{"path": [[5, 0]]}]}):
        with pytest.raises(ValueError):
            sk.parse(bad)


def test_simulated_sketches_only_use_what_was_seen(world):
    timeline, _ = world
    timeline.state[:, :7] = MISSING
    made = [sk.simulate(timeline, 100, v, np.random.default_rng(i)) for i in range(40) for v in (0, 1)]
    real = [m for m in made if m]
    assert real and all(2 <= len(s.players) <= 3 for s, _ in real)
    assert all(100 <= a < b <= 130 for _, (a, b) in real)
    assert {p.team for s, _ in real for p in s.players} == {0, 1}
