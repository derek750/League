"""Infer each player's role. The feed doesn't record it.

Evidence comes from early positions, farm, and who shares a lane with whom. Champion
is never used, because roles feed the search and champions are analysed later.
"""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations, permutations

from ghostline import config
from ghostline.geometry import lane_zone

ROLES = ("top", "jungle", "mid", "bot", "support")
TEMPERATURE = 0.25  # how sharply a score difference turns into confidence


@dataclass
class TeamEvidence:
    """What one team did early in one game."""

    zones: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    together: Counter = field(default_factory=Counter)  # pairs seen side by side in a side lane
    samples: int = 0
    lane_farm: dict[str, int] = field(default_factory=dict)
    jungle_farm: dict[str, int] = field(default_factory=dict)

    def add(self, positions: dict[str, tuple[float, float]]) -> None:
        """Add one early snapshot of the team's living players."""
        self.samples += 1
        zone = {p: lane_zone(*xy) for p, xy in positions.items()}
        for p, z in zone.items():
            self.zones[p][z] += 1
        radius = config.load()["roles"]["pair_radius"]
        for a, b in combinations(sorted(positions), 2):
            if zone[a] in ("top", "bot") and math.dist(positions[a], positions[b]) < radius:
                self.together[a, b] += 1


def _score_table(players: list[str], ev: TeamEvidence, prior: dict[str, dict[str, float]]) -> dict[tuple, float]:
    """Score every way of giving these five players the five roles."""

    def share(p: str, *zones: str) -> float:
        seen = sum(n for z, n in ev.zones[p].items() if z != "base")
        return sum(ev.zones[p][z] for z in zones) / seen if seen else 0.0

    most_lane = max([ev.lane_farm.get(p, 0) for p in players]) or 1
    all_jungle = sum(ev.jungle_farm.get(p, 0) for p in players) or 1
    lane = {p: ev.lane_farm.get(p, 0) / most_lane for p in players}
    jungle = {p: ev.jungle_farm.get(p, 0) / all_jungle for p in players}
    pairs = {(a, b): ev.together[min(a, b), max(a, b)] / max(ev.samples, 1) for a in players for b in players}
    weight = config.load()["roles"]["prior_weight"]

    table = {}
    for order in permutations(players):
        top, jgl, mid, bot, sup = order
        table[order] = (
            share(jgl, "jungle") + jungle[jgl]
            + share(mid, "mid")
            + pairs[bot, sup]  # works during lane swaps too, when the pair starts top
            + lane[bot] - lane[sup] + lane[top]
            + 0.5 * (share(top, "top") + share(bot, "bot") + share(sup, "bot"))
            + weight * sum(prior.get(p, {}).get(r, 0.0) for p, r in zip(order, ROLES))
        )  # fmt: skip
    return table


def _marginals(table: dict[tuple, float]) -> dict[str, dict[str, float]]:
    """Probability of each role for each player, over all assignments."""
    best = max(table.values())
    weights = {order: math.exp((s - best) / TEMPERATURE) for order, s in table.items()}
    total = sum(weights.values())
    out = defaultdict(lambda: dict.fromkeys(ROLES, 0.0))
    for order, w in weights.items():
        for p, r in zip(order, ROLES):
            out[p][r] += w / total
    return dict(out)


def assign(teams: dict[tuple, tuple[list[str], TeamEvidence]]) -> dict[tuple, dict[str, tuple[str, float, str]]]:
    """Give every team exactly one of each role.

    Returns {team key: {player: (role, confidence, role from this game alone)}}. Two passes:
    first each game alone, then again with the same player's other games as a prior.
    """
    alone = {key: _marginals(_score_table(players, ev, {})) for key, (players, ev) in teams.items()}
    totals, games = defaultdict(Counter), Counter()
    for marginals in alone.values():
        for p, m in marginals.items():
            totals[p].update(m)
            games[p] += 1

    result = {}
    for key, (players, ev) in teams.items():
        others = {
            p: {r: (totals[p][r] - alone[key][p][r]) / (games[p] - 1) for r in ROLES}
            for p in players
            if games[p] > 1
        }
        first = _score_table(players, ev, {})
        final = _score_table(players, ev, others)
        chosen, solo = max(final, key=final.get), max(first, key=first.get)
        marginals = _marginals(final)
        solo_role = dict(zip(solo, ROLES))
        result[key] = {p: (r, marginals[p][r], solo_role[p]) for p, r in zip(chosen, ROLES)}
    return result
