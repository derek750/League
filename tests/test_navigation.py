import struct

from ghostline.navigation import blocked, overlay, read_grid


def test_navigation_grid_extracts_walls_and_side_masks():
    header = struct.pack("<BH7fII", 7, 0, 0, 0, 0, 100, 0, 100, 50, 2, 2)
    flags = struct.pack("<4H", 0, 2, 0x440, 0x840)
    frame, cells = read_grid(header + bytes(48 * 4) + flags)
    assert frame["cell"] * frame["units"] == 50
    assert blocked(cells).tolist() == [[0, 3], [2, 1]]

    # An overlay can extend outside the grid. Only the overlapping cell changes.
    rect = struct.pack("<BBiiIIHHB", 1, 1, -1, 0, 2, 1, 0, 2, 0)
    assert blocked(overlay(cells, rect)).tolist() == [[3, 3], [2, 1]]
    assert blocked(cells).tolist() == [[0, 3], [2, 1]]
