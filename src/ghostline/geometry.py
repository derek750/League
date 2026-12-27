"""One fixed map frame for every game, and the mirror between the two sides."""

from ghostline import config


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
