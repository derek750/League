"""Made-up games, so the viewer can be built and tested without the licensed data.

Nothing here comes from a real match. Players follow scripted paths between landmarks,
with the same kinds of gaps the real feeds have.
"""

import numpy as np
import polars as pl

from ghostline import config, windows
from ghostline.clean import SCHEMAS
from ghostline.geometry import to_uv
from ghostline.positions import split_segments
from ghostline.roles import ROLES

NAME = "demo"  # stands in for a --series number, so files go to clean_demo and windows_demo
F, S = pl.Float64, pl.String
DURATION = 1500
# Blue's stops in map units, as (game second, x, y). Red walks the mirror image, a little off.
HOME = (700, 700)
STOPS = {
    "top": [(0, *HOME), (45, 1300, 9500), (420, 2200, 12300), (700, 1500, 10800), (900, 4600, 10200), (1200, 6500, 8300)],
    "jungle": [(0, *HOME), (55, 3800, 7900), (150, 7800, 4000), (260, 9800, 4600), (300, 9500, 4200), (420, 12500, 3500), (640, 9700, 4500), (900, 5200, 10100), (1200, 6800, 7900)],  # fmt: skip
    "mid": [(0, *HOME), (40, 6600, 6700), (390, 7200, 7000), (420, 12300, 3300), (640, 9200, 5200), (900, 5600, 9500), (1200, 7300, 7800)],
    "bot": [(0, *HOME), (45, 10600, 1300), (400, 12300, 1900), (425, 13300, 3900), (640, 10300, 4100), (900, 8800, 8300), (1200, 7700, 7400)],
    "support": [(0, *HOME), (45, 10900, 1500), (400, 12600, 2100), (425, 13500, 4100), (640, 10100, 4700), (900, 6000, 9700), (1200, 7500, 7100)],
}  # fmt: skip
CHAMPIONS = (
    [("Garen", "Lee Sin", "Ahri", "Jinx", "Thresh"), ("Darius", "Vi", "Orianna", "Ashe", "Leona")],
    [("Ornn", "Sejuani", "Azir", "Kai'Sa", "Nautilus"), ("Gnar", "Viego", "Syndra", "Ezreal", "Braum")],
)
# (game second, kind, side, killer role, victim role, x, y). Tower spots are the public ones.
SCRIPT = [
    (310, "dragon", "blue", "jungle", None, None, None),
    (424, "kill", "blue", "bot", "bot", 13300, 4300),
    (428, "kill", "blue", "mid", "support", 13600, 4600),
    (445, "tower", "blue", "bot", None, 13866, 4505),
    (500, "grub", "red", "jungle", None, None, None),
    (505, "grub", "red", "jungle", None, None, None),
    (648, "dragon", "red", "jungle", None, None, None),
    (655, "kill", "red", "mid", "jungle", 9700, 4500),
    (905, "herald", "blue", "jungle", None, None, None),
    (980, "tower", "blue", "top", None, 8955, 8510),
    (1210, "baron", "blue", "jungle", None, None, None),
    (1230, "kill", "red", "bot", "top", 6500, 8300),
    (1400, "inhibitor", "blue", "mid", None, 11598, 11667),
    (DURATION, "nexus", "blue", "mid", None, 12960, 12960),
]
RESPAWN_S = 25


def _path(rng: np.random.Generator, side: str, role: str) -> np.ndarray:
    """Position at every second, in map units."""
    t = np.arange(DURATION + 1)
    stops = np.array(STOPS[role], float)
    walk = np.stack([np.interp(t, stops[:, 0], stops[:, i]) for i in (1, 2)], 1)
    if side == "red":
        size = config.load()["map"]["mirror_sum"]
        walk = size - walk[:, ::-1] + 500 * np.minimum(t, 60)[:, None] / 60
    return np.clip(walk + rng.normal(0, 40, walk.shape), 100, 14750)


def _game(number: int, clean: dict[str, list]) -> None:
    rng = np.random.default_rng(config.load()["seed"] + number)
    key = (f"demo-series-{number}", 1, f"demo-game-{number}")
    teams = {"blue": ("demo-blue", "Demo Blue"), "red": ("demo-red", "Demo Red")}
    who = {(side, role): f"demo-{side}-{role}" for side in teams for role in ROLES}
    deaths = [(at, "red" if side == "blue" else "blue", victim) for at, kind, side, _, victim, *_ in SCRIPT if kind == "kill"]

    # Events, then a respawn after each death.
    rows = []
    for at, kind, side, killer, victim, x, y in SCRIPT:
        other = "red" if side == "blue" else "blue"
        helpers = [who[side, r] for r in ("jungle", "support") if r != killer] if kind == "kill" else []
        # A building's id starts with the side that loses it, which is how the game state reads it.
        target = who[other, victim] if victim else f"{other}-{kind}-{at}" if kind in ("tower", "inhibitor") else f"demo-{kind}"
        rows.append((at, kind, teams[side][0], who[side, killer], target, helpers, x, y))
    rows += [(at + RESPAWN_S, "respawn", teams[side][0], who[side, role], who[side, role], [], None, None) for at, side, role in deaths]
    for seq, (at, kind, team, actor, target, helpers, x, y) in enumerate(sorted(rows, key=lambda r: r[0]), 1):
        uv = to_uv(x, y) if x is not None else (None, None)
        clean["events"].append((*key, seq, f"{key[2]}-{seq}", "", at, f"demo-{kind}", kind, team, "player", actor, "", target, helpers, x, y, *uv, None, None, None, None))  # no countdowns or gold  # fmt: skip

    # Everyone is seen at the same moments, with a few long gaps, like in the real feeds.
    seen = [t for t in range(DURATION + 1) if rng.random() < 0.55 and not (180 <= t % 400 < 195)]
    kills = {who[s, r]: 0 for s, r in who}
    died, helped = dict(kills), dict(kills)
    for _, kind, _, actor, target, helpers, *_ in rows:
        if kind == "kill":
            kills[actor] += 1
            died[target] += 1
            for h in helpers:
                helped[h] += 1
    names = CHAMPIONS[number % len(CHAMPIONS)]
    for (side, role), player in who.items():
        path = _path(rng, side, role)
        dead = [at for at, s, r in deaths if (s, r) == (side, role)]
        for at in dead:  # walk back out from the base after respawning
            base = np.array(HOME if side == "blue" else (14150, 14150), float)
            back = np.arange(at + RESPAWN_S, min(at + RESPAWN_S + 40, DURATION + 1))
            path[at + RESPAWN_S : back[-1] + 1] = base + (path[back[-1]] - base) * ((back - back[0]) / 40)[:, None]
        life = lambda t: sum((t >= at) + (t >= at + RESPAWN_S) for at in dead)
        track = [(t, *path[t], life(t)) for t in seen]
        for (t, x, y, lives), segment in zip(track, split_segments(track)):
            clean["positions"].append((*key, player, teams[side][0], side, t, x, y, *to_uv(x, y), lives % 2 == 0, segment))
        rate = 3 if role == "support" else 6
        for t in range(0, DURATION + 1, 10):
            clean["gold"].append((*key, player, t, 500 + rate * t, (500 + rate * t) % 900))
        for t, item in ((0, "Doran's Blade"), (420, "Boots"), (900, "Long Sword")):
            clean["items"].append((*key, player, t, f"demo-{item}", item, "purchased", 1))
        champion = names[side == "red"][ROLES.index(role)]
        clean["participants"].append((
            *key, teams[side][0], side, player, f"{side.title()} {role.title()}", champion.lower(), champion,
            kills[player], died[player], helped[player], role, 1.0, role,
        ))  # fmt: skip

    clean["games"].append((
        *key, 1, "Demo Cup - Week 1", "Demo Cup", "Made up", f"2026-04-{number + 1:02d}T12:00:00Z", "", "16.4", DURATION,
        "demo-blue", "blue", *teams["blue"], *teams["red"], seen[0], len(seen), 0.0, 0.0, 14850.0, 14850.0,
    ))  # fmt: skip


def run(games: int = 3) -> None:
    """Write made-up cleaned tables, then build windows from them the normal way."""
    clean = {name: [] for name in SCHEMAS}
    for number in range(games):
        _game(number, clean)
    out = windows.folder(NAME, "clean")
    extra = {"participants": {"role": S, "role_confidence": F, "role_from_game_alone": S}}
    for name, schema in SCHEMAS.items():
        pl.DataFrame(clean[name], schema=schema | extra.get(name, {}), orient="row").write_parquet(out / f"{name}.parquet")
    windows.run(NAME)
