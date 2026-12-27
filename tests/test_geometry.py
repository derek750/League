import math

import pytest

from ghostline.geometry import from_uv, lane_zone, mirror_uv, to_uv

# Rough public Summoner's Rift locations, not taken from the dataset.
BLUE_BASE, RED_BASE = (1500, 1600), (13300, 13300)
DRAGON, BARON = (9900, 4400), (5000, 10400)
BLUE_TOP_TOWER, RED_TOP_TOWER = (1000, 10400), (4300, 13900)


def mirrored(point):
    return from_uv(*mirror_uv(*to_uv(*point)))


def test_uv_round_trip():
    assert from_uv(*to_uv(1234, 9876)) == pytest.approx((1234, 9876))


def test_everything_on_the_map_is_inside_the_unit_square():
    for corner in ((0, 0), (14850, 0), (0, 14850), (14850, 14850)):
        assert all(0 <= c <= 1 for c in to_uv(*corner))


def test_mirror_swaps_the_bases():
    assert math.dist(mirrored(BLUE_BASE), RED_BASE) < 400
    assert math.dist(mirrored(RED_BASE), BLUE_BASE) < 400


def test_mirror_keeps_both_pits_in_place():
    assert math.dist(mirrored(DRAGON), DRAGON) < 900
    assert math.dist(mirrored(BARON), BARON) < 900
    assert math.dist(mirrored(DRAGON), BARON) > 5000  # a 180 degree turn would fail here


def test_mirror_keeps_lanes():
    assert math.dist(mirrored(BLUE_TOP_TOWER), RED_TOP_TOWER) < 400
    assert lane_zone(*BLUE_TOP_TOWER) == lane_zone(*mirrored(BLUE_TOP_TOWER)) == "top"


def test_mirror_twice_is_no_change():
    assert mirror_uv(*mirror_uv(0.2, 0.7)) == pytest.approx((0.2, 0.7))
