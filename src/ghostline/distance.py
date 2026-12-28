"""How far apart two spots are. Add walking distance here later and name it in config.toml."""

from collections.abc import Callable

import torch

# Takes points shaped [..., 2] and one spot (u, v), both in the unit square.
Distance = Callable[[torch.Tensor, tuple[float, float]], torch.Tensor]


def straight(points: torch.Tensor, spot: tuple[float, float]) -> torch.Tensor:
    return torch.hypot(points[..., 0] - spot[0], points[..., 1] - spot[1])


DISTANCES: dict[str, Distance] = {"straight": straight}
