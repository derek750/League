"""Turn windows and sketches into the tokens the encoder reads.

A token is one player seen at one moment: role, team, position, time offset and whether
they are alive. Champion, player, team name, patch and game time are never included.
"""

from dataclasses import dataclass, fields

import numpy as np
import torch

from ghostline import config
from ghostline.sketch import Drawn, Sketch
from ghostline.windows import OBSERVED, Timeline

NO_ROLE, UNKNOWN_LIFE = 5, 2


@dataclass
class Tokens:
    """One batch, each field shaped [batch, tokens] (uv has a last axis of 2)."""

    role: torch.Tensor
    team: torch.Tensor  # 0 is us, 1 is them
    uv: torch.Tensor
    time: torch.Tensor  # seconds from the start of the window or the play
    life: torch.Tensor  # 0 dead, 1 alive, 2 unknown
    real: torch.Tensor  # False where there is nothing to read

    def to(self, device) -> "Tokens":
        return Tokens(*(getattr(self, f.name).to(device) for f in fields(self)))


def _oriented(uv: torch.Tensor, views: torch.Tensor) -> torch.Tensor:
    """Positions with "us" bottom-left. uv is [batch, ..., 2]."""
    turned = 1 - uv.flip(-1)
    return torch.where(views.view(-1, *[1] * (uv.dim() - 1)).bool(), turned, uv)


class Tokenizer:
    def __init__(self, timeline: Timeline, device: torch.device) -> None:
        self.device, self.length = device, config.load()["windows"]["length_s"]
        self.keep = config.load()["encoder"]["snapshots"]
        self.uv = torch.from_numpy(timeline.uv.astype(np.float32)).to(device)
        observed = timeline.state == OBSERVED
        self.observed = torch.from_numpy(observed).to(device)
        self.alive = torch.from_numpy(timeline.alive).to(device)
        # For every row, the nearest rows at or before and at or after it that hold a snapshot.
        rows, snap = np.arange(len(observed)), observed.any(1)
        before = np.maximum.accumulate(np.where(snap, rows, -(10**9)))
        after = np.minimum.accumulate(np.where(snap, rows, 10**9)[::-1])[::-1].copy()
        self.before, self.after = (torch.from_numpy(a).to(device) for a in (before, after))
        role = torch.arange(10, device=device) % 5
        self.slot_role, self.slot_team = role, torch.arange(10, device=device) // 5

    def windows(self, row: torch.Tensor, views: torch.Tensor, rng: torch.Generator | None = None) -> Tokens:
        """A fixed number of snapshots per window, evenly spread. With rng, the spacing is jittered."""
        step = self.length / self.keep
        place = torch.arange(self.keep, device=self.device) + 0.5
        place = place + (torch.rand(len(row), self.keep, device=self.device, generator=rng) - 0.5 if rng else 0)
        want = row[:, None] + (place * step).round().long()
        before, after, end = self.before[want], self.after[want], row[:, None] + self.length
        gap_before = torch.where(before >= row[:, None], want - before, 10**6)
        gap_after = torch.where(after <= end, after - want, 10**6)
        pick = torch.where(gap_before <= gap_after, before, after)
        fresh = torch.minimum(gap_before, gap_after) < 10**6
        fresh[:, 1:] &= pick[:, 1:] != pick[:, :-1]
        pick = torch.where(fresh, pick, row[:, None])  # [batch, snapshots]

        # Slots in the order us then them, whichever side "us" is.
        order = (torch.arange(10, device=self.device)[None] + 5 * views[:, None]) % 10
        at = (pick[:, :, None], order[:, None, :])
        flat = lambda x: x.reshape(len(row), -1)
        grid = lambda x: flat(x.expand(len(row), self.keep, 10))
        return Tokens(
            role=grid(self.slot_role[None, None]), team=grid(self.slot_team[None, None]),
            uv=_oriented(self.uv[at], views).reshape(len(row), -1, 2),
            time=grid((pick - row[:, None])[:, :, None]).float(), life=flat(self.alive[at]).long(),
            real=flat(self.observed[at] & fresh[:, :, None]),
        )  # fmt: skip

    def simulate(self, row: torch.Tensor, views: torch.Tensor, rng: torch.Generator) -> tuple[Tokens, torch.Tensor, torch.Tensor]:
        """Fake a coach's sketch of each window.

        Keeps 2-5 living players, cuts each path to a start and an end, adds position and
        timing noise, and sometimes drops the role labels. Half the sketches cover only part
        of the window. Returns the tokens, [first, last] row of each play, and which are usable.
        """
        s, n, device = config.load()["simulate"], len(row), self.device
        rand = lambda *shape: torch.rand(*shape, device=device, generator=rng)
        whole = rand(n) < 0.5
        seconds = torch.where(whole, self.length, s["min_play_s"] + (rand(n) * (self.length + 1 - s["min_play_s"])).long())
        first = row + (rand(n) * (self.length + 1 - seconds)).long()

        offsets = torch.arange(self.length + 1, device=device)
        rows = first[:, None] + offsets
        order = (torch.arange(10, device=device)[None] + 5 * views[:, None]) % 10
        at = (rows.clamp(max=len(self.uv) - 1)[:, :, None], order[:, None, :])
        usable = self.observed[at] & self.alive[at] & (offsets[None] <= seconds[:, None])[:, :, None]
        seen = usable.sum(1) >= 2  # [batch, 10]
        low, high = s["players"]
        want = low + (rand(n) * (high - low + 1)).long()
        ok = seen.sum(1) >= want

        chosen = torch.where(seen, rand(n, 10), -1.0).topk(high, dim=1).indices  # [batch, high]
        used = torch.arange(high, device=device)[None] < want[:, None]
        count = usable.long()
        start = count.argmax(1).gather(1, chosen)
        stop = self.length - count.flip(1).argmax(1).gather(1, chosen)
        time = torch.stack([start, stop], 2)  # [batch, high, 2]
        slot = order.gather(1, chosen)
        uv = _oriented(self.uv[(first[:, None, None] + time).clamp(max=len(self.uv) - 1), slot[:, :, None]], views)
        uv = (uv + torch.randn(uv.shape, device=device, generator=rng) * s["position_noise"]).clamp(0, 1)
        noisy = time + torch.randn(time.shape, device=device, generator=rng) * s["time_noise_s"]
        noisy = torch.minimum(noisy.clamp(min=0), seconds[:, None, None].float()).sort(2).values
        labelled = rand(n) >= s["drop_roles"]
        role = torch.where(labelled[:, None], self.slot_role[chosen], NO_ROLE)
        pair = lambda x: x[:, :, None].expand(n, high, 2).reshape(n, -1)
        tokens = Tokens(
            role=pair(role), team=pair(self.slot_team[chosen]), uv=uv.reshape(n, -1, 2), time=noisy.reshape(n, -1),
            life=torch.full((n, 2 * high), UNKNOWN_LIFE, device=device), real=pair(used),
        )  # fmt: skip
        return tokens, torch.stack([first, first + seconds], 1), ok


def from_sketch(s: Sketch) -> Tokens:
    """Tokens for one drawn sketch."""
    points = [(p, *point) for p in s.players for point in p.points]
    column = lambda values, kind: torch.tensor([values], dtype=kind)
    return Tokens(
        role=column([NO_ROLE if p.role is None else p.role for p, *_ in points], torch.long),
        team=column([p.team for p, *_ in points], torch.long),
        uv=torch.tensor([[[u, v] for _, _, u, v in points]], dtype=torch.float32),
        time=column([t for _, t, _, _ in points], torch.float32),
        life=torch.full((1, len(points)), UNKNOWN_LIFE), real=torch.ones(1, len(points), dtype=torch.bool),
    )  # fmt: skip


def to_sketches(tokens: Tokens, plays: torch.Tensor) -> list[Sketch]:
    """Simulated tokens as sketches, so the simple search sees exactly the same drawings."""
    t = tokens.to("cpu")
    out = []
    for i in range(len(t.role)):
        players = []
        for a in range(0, t.role.shape[1], 2):
            if t.real[i, a]:
                points = [(float(t.time[i, b]), float(t.uv[i, b, 0]), float(t.uv[i, b, 1])) for b in (a, a + 1)]
                role = int(t.role[i, a])
                players.append(Drawn(int(t.team[i, a]), points, None if role == NO_ROLE else role))
        out.append(Sketch("simulated", players, float(plays[i, 1] - plays[i, 0])))
    return out
