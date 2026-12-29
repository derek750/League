"""Per-player movement during one interval at an objective."""

import numpy as np

from ghostline import config
from ghostline.geometry import from_uv
from ghostline.windows import MISSING, OBSERVED, Timeline


def _enemy_projection(start: np.ndarray, movement: np.ndarray, visible: np.ndarray, radius: float) -> np.ndarray:
    """Project our displacement onto the direction to the closest nearby enemy at the start."""
    delta = start[None, 5:] - start[:5, None]
    distance = np.linalg.norm(delta, axis=-1)
    distance[:, ~visible[5:]] = np.inf
    closest = np.arange(5), distance.argmin(axis=1)
    length = distance[closest]
    dot = (movement * delta[closest]).sum(axis=1)
    return np.divide(dot, length, out=np.full(5, np.nan), where=(length > 0) & (length <= radius))


def _spread(at: np.ndarray, tracked: np.ndarray) -> np.ndarray:
    """Mean separation from the same participating teammates at both ends."""
    distance = np.linalg.norm(at[:, :, None] - at[:, None, :], axis=-1)
    pairs = tracked[:, None] & tracked[None, :] & ~np.eye(5, dtype=bool)
    total = np.where(pairs, distance, 0).sum(axis=-1)
    count = pairs.sum(axis=-1)
    return np.divide(total, count, out=np.full_like(total, np.nan), where=count > 0)


def measure(
    timeline: Timeline, pit: tuple[float, float], radius: float, *, segment: np.ndarray | None = None
) -> dict[str, np.ndarray]:
    """Measure an inclusive interval, with our team in slots 0–4. Each result has five entries.

    Positive pit, enemy and cohesion mean moving towards the objective, towards an
    opponent and closer together respectively, in map units. An opponent moving
    towards a stationary team contributes zero. Missing measurements are NaN.

    Involvement requires a living position inside the radius at either endpoint.
    Observed and known are fractions of the two endpoints. Movement additionally
    requires a continuous track through the interval. If provided, segment
    contains track IDs per second and player, with -1 for unknown IDs.
    """
    if len(timeline.state) < 2:
        raise ValueError("An interval needs a start and an end")
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    xy = (timeline.uv - np.asarray(pit, dtype=float)) * scale
    known = (timeline.state != MISSING) & timeline.alive
    ends = [0, -1]
    at = xy[ends, :5]
    distance = np.where(known[ends, :5], np.linalg.norm(at, axis=-1), np.nan)
    involved = (distance <= radius).any(axis=0)

    if segment is not None:
        first, last = segment[ends, :5]
        tracked = involved & known[ends, :5].all(axis=0) & (first >= 0) & (first == last)
    else:
        # Longer breaks between segments leave a missing row in the timeline.
        # A jump between consecutive observations has no such row.
        clean = config.load()["clean"]
        steps = np.linalg.norm(np.diff(xy[:, :5], axis=0), axis=-1)
        walking = (steps <= clean["jump_speed"] + clean["jump_slack"]).all(axis=0)
        tracked = involved & known[:, :5].all(axis=0) & walking
    spread = _spread(at, tracked)
    movement = at[1] - at[0]
    enemy = _enemy_projection(xy[0], movement, known[0], radius)
    centre = np.where(tracked[:, None], movement, 0).sum(0) / max(1, tracked.sum())
    return {
        "displacement": np.where(tracked, np.linalg.norm(movement, axis=1), np.nan),
        "divergence": np.where(tracked, np.linalg.norm(movement - centre, axis=1), np.nan),
        "start_distance": distance[0],
        "end_distance": distance[1],
        "pit": np.where(tracked, distance[0] - distance[1], np.nan),
        "enemy": np.where(tracked, enemy, np.nan),
        "cohesion": spread[0] - spread[1],
        "spread": spread[0],
        "involved": involved,
        "observed": (timeline.state[ends, :5] == OBSERVED).mean(axis=0),
        "known": known[ends, :5].mean(axis=0),
        "alive": timeline.alive[0, :5].copy(),
    }
