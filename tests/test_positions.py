import pytest

from ghostline.positions import position_at, split_segments


def test_walking_stays_in_one_segment():
    assert split_segments([(0, 0, 0, 0), (2, 700, 0, 0), (5, 1700, 0, 0)]) == [0, 0, 0]


def test_a_gap_over_five_seconds_breaks_the_track():
    assert split_segments([(0, 0, 0, 0), (5, 0, 0, 0), (11, 0, 0, 0)]) == [0, 0, 1]


def test_death_and_respawn_break_the_track():
    assert split_segments([(0, 0, 0, 0), (1, 0, 0, 1), (2, 0, 0, 2)]) == [0, 1, 2]


def test_a_recall_or_teleport_breaks_the_track():
    assert split_segments([(0, 9000, 2000, 0), (1, 400, 400, 0)]) == [0, 1]


def test_interpolates_inside_a_segment_and_says_so():
    assert position_at([0, 4], [(0, 0), (400, 0)], [0, 0], 1) == (pytest.approx(100), 0, True)
    assert position_at([0, 4], [(0, 0), (400, 0)], [0, 0], 4) == (400, 0, False)


def test_never_interpolates_between_segments_or_past_the_ends():
    assert position_at([0, 4], [(0, 0), (400, 0)], [0, 1], 2) is None
    assert position_at([3, 4], [(0, 0), (400, 0)], [0, 0], 1) is None
    assert position_at([3, 4], [(0, 0), (400, 0)], [0, 0], 9) is None
