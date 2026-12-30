"""Game rules by patch, and the public positions of the buildings."""

import math
import re
import tomllib
from functools import cache
from pathlib import Path

# Public map coordinates in map units.
_TOWERS = {
    "blue": {
        "top-outer": (981, 10441), "top-inner": (1512, 6699), "top-base": (1169, 4287),
        "mid-outer": (5846, 6396), "mid-inner": (5048, 4812), "mid-base": (3651, 3696),
        "bot-outer": (10504, 1029), "bot-inner": (6919, 1483), "bot-base": (4281, 1253),
        "nexus-top": (1748, 2270), "nexus-bot": (2177, 1807),
    },
    "red": {
        "top-outer": (4318, 13875), "top-inner": (7943, 13411), "top-base": (10481, 13650),
        "mid-outer": (8955, 8510), "mid-inner": (9767, 10113), "mid-base": (11134, 11207),
        "bot-outer": (13866, 4505), "bot-inner": (13327, 8226), "bot-base": (13624, 10572),
        "nexus-top": (12611, 13084), "nexus-bot": (13052, 12612),
    },
}  # fmt: skip
_INHIBITORS = {
    "blue": {"top": (1171, 3571), "mid": (3203, 3208), "bot": (3452, 1236)},
    "red": {"top": (11261, 13676), "mid": (11598, 11667), "bot": (13604, 11316)},
}
_NEXUS = {"blue": (1572, 1678), "red": (13243, 13235)}  # where the feed records them falling
BUILDINGS = [
    *((f"{side}-tower-{name}", "tower", side, xy) for side, all_ in _TOWERS.items() for name, xy in all_.items()),
    *((f"{side}-inhibitor-{name}", "inhibitor", side, xy) for side, all_ in _INHIBITORS.items() for name, xy in all_.items()),
    *((f"{side}-nexus", "nexus", side, xy) for side, xy in _NEXUS.items()),
]
NEAR = 700  # map units. Closer than any two buildings of one kind, apart from the nexus towers

# Keep the side lanes' stagger on the narrower map artwork. Only pull markers
# near walls back into the lane. BUILDINGS still matches events in game units.
TOWER_MARKERS = {
    "blue-tower-top-inner": (1340, 6699),
    "blue-tower-bot-inner": (6919, 1270),
    "blue-tower-mid-inner": (4990, 4870),
    "red-tower-top-inner": (7943, 13610),
    "red-tower-mid-inner": (9830, 10050),
    "red-tower-bot-outer": (13800, 4505),
    "red-tower-bot-inner": (13420, 8226),
}


def building_at(kind: str, x: float, y: float) -> str | None:
    """The building of this kind nearest to a spot, or None if none is close."""
    near = [(math.dist(xy, (x, y)), name) for name, k, _, xy in BUILDINGS if k == kind]
    distance, name = min(near)
    return name if distance <= NEAR else None


@cache
def _patches() -> list[dict]:
    return tomllib.loads(Path(__file__).with_name("rules.toml").read_text())["patch"]


def patch_number(patch: str | None) -> tuple[int, int] | None:
    """Compare match and Riot patch names, e.g. 16.1 and 26.1."""
    found = re.fullmatch(r"(\d+)\.(\d+)(?:\.\d+)*", patch or "")
    if not found:
        return None
    major, minor = int(found[1]), int(found[2])
    return (major - 10 if major in (25, 26) else major, minor)


def for_patch(patch: str | None) -> dict | None:
    """Use the most recent rules in this season, never carry them into an unknown season."""
    version = patch_number(patch)
    if version is None:
        return None
    major, minor = version
    return next((p for p in reversed(_patches()) if p["from"][0] == major and p["from"][1] <= minor), None)
