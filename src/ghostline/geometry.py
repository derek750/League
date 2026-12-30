"""One fixed map frame for every game, and the mirror between the two sides."""

import numpy as np

from ghostline import config

ZONES = ("base", "mid", "top", "bot", "jungle")


def _frame() -> tuple[float, float]:
    m = config.load()["map"]
    return -m["margin"], m["mirror_sum"] + 2 * m["margin"]


def to_uv(x: float, y: float) -> tuple[float, float]:
    """Raw map units to the unit square. (0, 0) is the blue base corner."""
    low, size = _frame()
    return (x - low) / size, (y - low) / size


def from_uv(u: float, v: float) -> tuple[float, float]:
    low, size = _frame()
    return u * size + low, v * size + low


def mirror_uv(u: float, v: float) -> tuple[float, float]:
    """Swap the two bases but keep the dragon and Baron pits where they are.

    This reflects across the river line. A 180 degree turn would swap the pits.
    """
    return 1 - v, 1 - u


def lane_zone(x: float, y: float) -> str:
    """Coarse area of the map: base, top, mid, bot or jungle."""
    size = config.load()["map"]["mirror_sum"]
    if x + y < 5200 or x + y > 2 * size - 5200:
        return "base"
    if abs(x - y) < 1500:
        return "mid"
    if (x < 2200 and y > 4000) or (y > size - 2200 and x < size - 4000):
        return "top"
    if (y < 2200 and x > 4000) or (x > size - 2200 and y < size - 4000):
        return "bot"
    return "jungle"


def lane_zones(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """lane_zone for whole arrays, as places in ZONES. The first area that fits wins, as there."""
    size = config.load()["map"]["mirror_sum"]
    return np.select([
        (x + y < 5200) | (x + y > 2 * size - 5200),
        abs(x - y) < 1500,
        ((x < 2200) & (y > 4000)) | ((y > size - 2200) & (x < size - 4000)),
        ((y < 2200) & (x > 4000)) | ((x > size - 2200) & (y < size - 4000)),
    ], [0, 1, 2, 3], 4).astype(np.int8)
