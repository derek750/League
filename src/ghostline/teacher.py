"""The simple search's cost for many sketches and windows at once, for the encoder to learn from.

Same as Baseline, with shortcuts for speed: it looks at every third second, tries no speed
changes, and lets two unlabelled players match the same real player.
"""

import torch

from ghostline import config
from ghostline.tokens import NO_ROLE, Tokenizer, Tokens, _oriented

EVERY = 3  # seconds between the positions compared and the starts tried


def costs(tok: Tokenizer, sketch: Tokens, seconds: torch.Tensor, row: torch.Tensor, views: torch.Tensor, every: int = EVERY) -> torch.Tensor:
    """Cost of every sketch in every window, shaped [sketches, windows]. Lower is better."""
    s, dev, n = config.load()["search"], tok.device, len(row)
    slack = s["time_slack_s"] // every  # in steps, like everything below
    last = tok.length // every
    span = torch.arange(-slack, last + slack + 1, device=dev) * every
    order = (torch.arange(10, device=dev)[None] + 5 * views[:, None]) % 10
    at = ((row[:, None] + span).clamp(0, len(tok.uv) - 1)[:, :, None], order[:, None, :])
    place = _oriented(tok.uv[at], views).half()  # [windows, steps, slots, 2]
    known, alive = tok.known[at], tok.alive[at]

    b, p = sketch.real.nonzero(as_tuple=True)  # one entry per drawn point
    starts = torch.arange(last + 1, device=dev)
    fits = starts[None] * every + seconds[:, None] <= tok.length
    fits[:, 0] = True
    total = torch.zeros(len(sketch.role), len(starts), n, device=dev)
    for team in (0, 1):
        mine = sketch.team[b, p] == team
        bi, pi = b[mine], p[mine]
        if not len(bi):
            continue
        side = slice(5 * team, 5 * team + 5)
        gap = place[None, :, :, side] - sketch.uv[bi, pi][:, None, None, None].half()
        d = gap.square().sum(-1).sqrt().clamp(max=s["d_max"])  # [points, windows, steps, roles]
        d = torch.where(alive[None, :, :, side], d, s["d_max"]).masked_fill(~known[None, :, :, side], torch.inf)
        d = -torch.nn.functional.max_pool1d(-d.permute(0, 1, 3, 2).flatten(0, 2)[:, None], 2 * slack + 1, stride=1)
        d = d.view(len(bi), n, 5, last + 1)
        d = torch.where(d.isinf(), s["missing_cost"], d).float()
        when = ((sketch.time[bi, pi] / every).round().long()[:, None] + starts).clamp(max=last)  # [points, starts]
        cost = d.gather(3, when[:, None, None].expand(-1, n, 5, -1))  # [points, windows, roles, starts]

        # Average each player's points per role, then take the best role they could be.
        who, points = torch.unique(bi * 16 + sketch.player[bi, pi], return_inverse=True)
        count = torch.zeros(len(who), device=dev).index_add_(0, points, torch.ones(len(bi), device=dev))
        player = torch.zeros(len(who), *cost.shape[1:], device=dev).index_add_(0, points, cost) / count[:, None, None, None]
        role = torch.zeros(len(who), dtype=torch.long, device=dev).index_put_((points,), sketch.role[bi, pi])
        wrong = (role != NO_ROLE)[:, None] & (torch.arange(5, device=dev)[None] != role[:, None])
        best = player.masked_fill(wrong[:, None, :, None], torch.inf).amin(2)  # [players, windows, starts]
        total.index_add_(0, who // 16, best.transpose(1, 2))
    drawn = torch.zeros(len(sketch.role), 16, device=dev)
    drawn[b, sketch.player[b, p]] = 1
    total = total / drawn.sum(1).clamp(min=1)[:, None, None]
    return total.masked_fill(~fits[:, :, None], torch.inf).amin(1)
