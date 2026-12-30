import numpy as np
import pytest

from ghostline.behaviour import measure
from ghostline.geometry import mirror_uv, to_uv
from ghostline.windows import INTERPOLATED, MISSING, OBSERVED, Timeline

PIT = to_uv(9000, 4500)
RADIUS = 4500


def play() -> Timeline:
    """Two players approach one another, a third holds, everyone else far away."""
    uv = np.full((11, 10, 2), to_uv(1000, 12000))
    uv[:, 0] = np.linspace(to_uv(7000, 4500), PIT, 11)
    uv[:, 1] = np.linspace(to_uv(11000, 4500), to_uv(10000, 4500), 11)
    uv[:, 2] = PIT
    uv[:, 5] = to_uv(7500, 4500)
    return Timeline(uv, np.full((11, 10), OBSERVED, np.uint8), np.ones((11, 10), bool))


def test_grouping_and_individual_directions():
    t = play()
    result = measure(t, PIT, RADIUS)
    assert result["involved"].tolist() == [True, True, True, False, False]
    assert result["pit"][:3] == pytest.approx([2000, 1000, 0])
    assert result["displacement"][:3] == pytest.approx([2000, 1000, 0])
    assert result["divergence"][:3] == pytest.approx([5000 / 3, 4000 / 3, 1000 / 3])
    assert result["spread"][:3] == pytest.approx([3000, 3000, 2000])
    assert result["cohesion"][:3] == pytest.approx([2500, 2000, 1500])
    assert np.isnan(result["pit"][3:]).all()
    assert np.isnan(result["spread"][3:]).all()


def test_enemy_projection_counts_only_our_movement():
    t = play()
    t.uv[:, 5] = np.linspace(to_uv(6400, 5300), PIT, 11)
    t.uv[:, 6] = to_uv(7200, 4500)
    t.alive[0, 6] = False
    t.uv[:, 7] = to_uv(7400, 4500)
    t.state[0, 7] = MISSING
    result = measure(t, PIT, RADIUS)
    assert result["enemy"][0] == pytest.approx(-1200)
    assert result["enemy"][2] == pytest.approx(0)
    assert np.isnan(result["enemy"][1])  # nearest enemy further than radius
    t.uv[0, 5] = t.uv[0, 0]
    assert np.isnan(measure(t, PIT, RADIUS)["enemy"][0])  # undefined direction


def test_measures_survive_mirroring_the_map():
    t = play()
    expected = measure(t, PIT, RADIUS)
    t.uv = np.stack(mirror_uv(t.uv[..., 0], t.uv[..., 1]), axis=-1)
    result = measure(t, mirror_uv(*PIT), RADIUS)
    for key in expected:
        np.testing.assert_allclose(result[key], expected[key], atol=1e-8)


@pytest.mark.parametrize("break_kind", ["death", "gap", "jump"])
def test_broken_tracks_never_look_like_leaving(break_kind):
    t = play()
    if break_kind == "death":
        t.alive[5, 0] = False
    elif break_kind == "gap":
        t.state[5, 0] = MISSING
    else:
        t.uv[5, 0] = to_uv(1000, 1000)
    result = measure(t, PIT, RADIUS)
    assert result["involved"][0]
    assert np.isnan(result["divergence"][0]) and np.isnan(result["displacement"][0])
    assert np.isnan([result[key][0] for key in ("pit", "enemy", "cohesion", "spread")]).all()
    assert result["cohesion"][1:3] == pytest.approx([1000, 1000])


def test_endpoint_quality_and_lone_arrival():
    t = play()
    t.uv[:, 0] = np.linspace(to_uv(4000, 4500), to_uv(5000, 4500), 11)
    t.state[0, 0] = INTERPOLATED
    t.alive[0, 1] = False
    t.state[-1, 2] = MISSING
    result = measure(t, PIT, RADIUS)
    assert result["alive"][:3].tolist() == [True, False, True]
    assert result["known"][:3].tolist() == [1, 0.5, 0.5]
    assert result["observed"][:3].tolist() == [0.5, 1, 0.5]
    assert result["start_distance"][0] == pytest.approx(5000)
    assert result["end_distance"][0] == pytest.approx(4000)
    assert np.isnan(result["start_distance"][1])
    assert np.isnan(result["end_distance"][2])
    assert result["pit"][0] == pytest.approx(1000)
    assert np.isnan(result["pit"][1:]).all()
    assert np.isnan(result["cohesion"]).all()


def test_segments_must_match_and_be_known_even_for_a_one_second_step():
    t = play()
    step = Timeline(t.uv[:2], t.state[:2], t.alive[:2])
    segment = np.array([[0, -1, 1] + [0] * 7, [1, -1, 1] + [0] * 7])
    result = measure(step, PIT, RADIUS, segment=segment)
    assert np.isnan(result["pit"][:2]).all()
    assert result["pit"][2] == pytest.approx(0)
    step.state[-1, 2] = MISSING
    assert np.isnan(measure(step, PIT, RADIUS, segment=segment)["pit"]).all()
