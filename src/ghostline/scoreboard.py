"""Game-state search, scored: are the facts right, is a hidden play found, and is it kept?

The facts are graded against the full-state snapshots the feed sends during play. Only this
module reads those. The code that builds game state sees the cleaned events and nothing else.
The test games are never touched.
"""

import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import polars as pl
import torch

from ghostline import config, gamestate, search, sketch as sk
from ghostline.evaluate import fake_sketches, load_part, load_situations, rank_of
from ghostline.feed import game_events, read_envelopes
from ghostline.parallel import run_all
from ghostline.windows import folder, split_of

PITS = {
    "dragon": ("chemtechDrake", "cloudDrake", "hextechDrake", "infernalDrake", "mountainDrake", "oceanDrake", "elderDragon"),
    "baron": ("baron",),
    "herald": ("riftHerald",),
}
# Counts that are nearly always zero: our name, and the objectives in a snapshot that add up to it.
RARE = {
    "barons": ("slayBaron",), "heralds": ("slayRiftHerald",), "grubs": ("slayVoidGrub",), "elders": ("slayElderDragon",),
    "atakhans": ("slayVoraciousAtakhan", "slayThornboundAtakhan", "slayRuinousAtakhan"),
}  # fmt: skip
MONSTER_PIT = {m: pit for pit, names in PITS.items() for m in names}
SIDES = ("blue", "red")


def snapshots_of(row: dict) -> list[dict]:
    """The answer key for one series: what each full-state snapshot sent during play says."""
    found = []
    for ge in game_events(read_envelopes(config.data_dir() / row["file"])):
        e, game = ge.event, ge.game
        if not e.get("includesFullState") or game is None or ge.clock is None or ge.clock <= 0 or game.get("finished"):
            continue
        if e["type"].startswith(("series-ended", "team-won", "grid-")):
            continue
        teams = {t["side"]: t for t in game["teams"]}
        npcs = {c["id"]: c for c in game.get("nonPlayerCharacters") or []}
        towers = [s for s in game.get("structures") or [] if s["type"] == "tower"]
        shot = {"series_id": row["series_id"], "session": ge.session, "game_id": ge.game_id, "clock": ge.clock, "seq": ge.seq}
        for i, side in enumerate(SIDES):
            team = teams[side]
            shot[f"drakes_{i}"] = sum(
                o["completionCount"]
                for o in team.get("objectives") or []
                if o["id"].startswith("slay") and o["id"].endswith("Drake")
            )
            done = {o["id"]: o["completionCount"] for o in team.get("objectives") or []}
            for name, parts in RARE.items():
                shot[f"{name}_{i}"] = sum(done.get(p, 0) for p in parts)
            fallen = [s for s in game.get("structures") or [] if s["type"] == "fortifier" and s["side"] == side]
            shot[f"inhibitors_{i}"] = sum(bool(s["destroyed"]) for s in fallen)
            shot[f"alive_{i}"] = [p["id"] for p in team["players"] if p["alive"]]  # may list unused substitutes
            shot[f"towers_{i}"] = sum(bool(s["destroyed"]) for s in towers if s["side"] == side)
        shot["gold"] = teams["blue"]["moneyDifference"]  # its own field, which the events never carry
        for pit, names in PITS.items():
            shot[pit] = gamestate.ALIVE if any(npcs.get(m, {}).get("alive") for m in names) else gamestate.UPCOMING
            running = [
                c["respawnClock"]["currentSeconds"]
                for m in names
                if (c := npcs.get(m)) and (c.get("respawnClock") or {}).get("ticking") and not c.get("alive")
            ]
            shot[f"{pit}_in"] = min(running) if running else None
        found.append(shot)
    return found


def answer_key(n: int | None, games: pl.DataFrame) -> pl.DataFrame:
    """Snapshots of the graded games, read from the raw feeds once and then kept."""
    path = folder(n, "scoreboard") / "answer_key.parquet"
    needed = {"gold", *(f"{name}_{i}" for name in (*RARE, "inhibitors") for i in (0, 1))}
    if not path.exists() or not needed <= set(pl.read_parquet_schema(path)):  # a key from before these were graded
        series = set(games["series_id"])
        rows = [r for r in config.pick_series(n) if r["series_id"] in series]
        shots = [s for found in run_all(snapshots_of, rows, "answer key") for s in found]
        pl.DataFrame(shots, infer_schema_length=None).write_parquet(path)
    return pl.read_parquet(path).join(games.select("game_id", "session"), on=["game_id", "session"], how="semi")


def graded_games(n: int | None) -> pl.DataFrame:
    """Train and validation games. The test games stay unseen."""
    games = pl.read_parquet(folder(n, "clean") / "games.parquet")
    return games.filter(pl.col("scheduled_start").map_elements(split_of, return_dtype=pl.String) != "test")


def by_game(n: int | None, games: pl.DataFrame):
    """Each graded game's events in game-clock order, and the side of every team and player."""
    clean = folder(n, "clean")
    players = pl.read_parquet(clean / "participants.parquet", columns=["game_id", "team_id", "side", "player_id"])
    sides = gamestate.game_sides(games.to_dicts(), players.iter_rows())
    return gamestate.load_events(clean, games["game_id"].to_list()), sides


def state_at(events: list[dict], sides: dict, clock: int, seq: float) -> dict:
    """The situation at one place in the feed, built by the same code the search uses."""
    replay = gamestate.Replay(sides)
    for e in events:
        if (e["clock_s"], e["seq"]) <= (clock, seq):
            replay.apply(e)
    return replay.read(clock)


def facts(n: int | None) -> dict:
    """Compare our game state with the snapshots, and our spawn times with the spawn events."""
    games = graded_games(n)
    events, sides = by_game(n, games)
    names = ["drakes", "players alive", "towers down", *RARE, "inhibitors", "gold lead", *(f"{m} status" for m in PITS), "spawn times"]
    out = {name: {"right": 0, "wrong": 0, "unknown": 0} for name in names}
    extra = {f"{m} {when} countdown": {"right": 0, "wrong": 0, "unknown": 0} for m in PITS for when in ("first", "respawn")}
    failures = []

    def mark(table: dict, name: str, ours, theirs, close: int = 0, unknown=gamestate.UNKNOWN, **where) -> None:
        verdict = "unknown" if ours == unknown else "right" if abs(ours - theirs) <= close else "wrong"
        table[name][verdict] += 1
        if verdict != "right":
            failures.append({"fact": name, "ours": ours, "theirs": theirs, **where})

    for shot in answer_key(n, games).iter_rows(named=True):
        game = shot["game_id"]
        ours = state_at(events[game], sides[game], shot["clock"], shot["seq"])
        where = {"series": shot["series_id"], "game": game, "clock": shot["clock"], "seq": shot["seq"]}
        for side in (0, 1):
            mark(out, "drakes", ours["drakes"][side], shot[f"drakes_{side}"], **where)
            alive = sum(sides[game].get(p) == side for p in shot[f"alive_{side}"])  # substitutes aren't in the game
            mark(out, "players alive", ours["alive"][side], alive, **where)
            mark(out, "towers down", ours["towers"][side], shot[f"towers_{side}"], **where)
            for name in (*RARE, "inhibitors"):
                if ours[name][side] or shot[f"{name}_{side}"]:  # two zeros agree too easily to count
                    mark(out, name, ours[name][side], shot[f"{name}_{side}"], **where)
        mark(out, "gold lead", ours["gold"], shot["gold"], unknown=None, **where)
        for m in PITS:
            # A snapshot only knows whether the monster is on the map, so upcoming and gone count alike.
            status = ours[m] if ours[m] == gamestate.UNKNOWN else int(ours[m] != gamestate.ALIVE)
            mark(out, f"{m} status", status, int(shot[m] != gamestate.ALIVE), **where)
            if shot[f"{m}_in"] is not None:
                when = "respawn" if any(e["kind"] == m and e["clock_s"] <= shot["clock"] for e in events[game]) else "first"
                mark(extra, f"{m} {when} countdown", ours[f"{m}_in"], shot[f"{m}_in"], close=2, **where)

    offsets = config.load()["spawns"]
    for game, rows in events.items():
        seen = set()
        for e in rows:
            m = MONSTER_PIT.get(e["target_id"])
            if m is None or "respawned-" not in e["type"] or e["clock_s"] <= 0:
                continue
            kind = m if m in seen else f"first_{m}"
            seen.add(m)
            before = state_at(rows, sides[game], e["clock_s"] - 1, float("inf"))
            due = before[f"{m}_in"]
            predicted = gamestate.UNKNOWN if due == gamestate.UNKNOWN else e["clock_s"] - 1 + due
            where = {"series": e["series_id"], "game": game, "clock": e["clock_s"], "seq": e["seq"], "monster": e["target_id"]}
            mark(out, "spawn times", predicted, e["clock_s"] + offsets[kind], close=2, **where)
    path = folder(n, "scoreboard") / "failures.json"
    path.write_text(json.dumps(failures), encoding="utf-8")
    return {"facts": out, "extra": extra, "snapshots": len(answer_key(n, games)), "games": games.height}


def situation_of(state: dict, view: int) -> dict:
    """What a coach might say about this moment: the dragon, and the enemy's drakes.

    Unknown values are left out, because a coach can't ask for them.
    """
    out = {}
    if state["dragon"] in (gamestate.ALIVE, gamestate.UPCOMING):
        out["dragon"] = {"status": gamestate.STATUS[state["dragon"]]}
        if state["dragon"] == gamestate.UPCOMING and state["dragon_in"] != gamestate.UNKNOWN:
            slack = config.load()["scoreboard"]["timer_slack_s"]
            out["dragon"]["spawn_in_s"] = [max(0, state["dragon_in"] - slack), state["dragon_in"] + slack]
    if state["drakes"][1 - view] != gamestate.UNKNOWN:
        out["them"] = {"elemental_drakes": state["drakes"][1 - view]}
    return out


def showing(index: search.Index, item: dict) -> np.ndarray:
    """The windows that show the hidden play, the same test as rank_of."""
    length, (start, end) = config.load()["windows"]["length_s"], item["play"]
    covered = np.minimum(end, index.start + length) - np.maximum(start, index.start)
    return (index.game == item["game"]) & (covered >= config.load()["evaluate"]["must_cover"] * (end - start))


def _chunk(job: tuple) -> list[tuple]:
    """Ranks of a run of hidden plays, without and with their situation."""
    n, first, last = job
    torch.set_num_threads(1)
    timeline, index = load_part(n, "validation")
    items = fake_sketches(timeline, index, config.load()["scoreboard"]["sketches"])[first:last]
    states = load_situations(n, "validation")
    method = search.Baseline(timeline, index, states)
    everything, most, out = np.ones(len(index.row), bool), max(config.load()["evaluate"]["ks"]), []
    for item in items:
        points = method.point_costs(item["sketch"])  # the same drawing, searched twice
        plain = rank_of(index.distinct(method.match(item["sketch"], points).cost, everything, most), index, item)
        here = showing(index, item)
        window = int(np.flatnonzero(here)[0])
        row = int(index.row[window] - index.start[window]) + item["play"][0]
        asked = situation_of(states.read(row), item["view"])
        costs = method.match(replace(item["sketch"], state=sk.parse_state(asked)), points).cost
        kept = bool(np.isfinite(costs[item["view"]][here]).any())
        rank = rank_of(index.distinct(costs, everything, most), index, item)
        out.append((plain or 10**6, rank or 10**6, kept, len(asked)))
    return out


def plays(n: int | None) -> dict:
    """Hide a real play, then search for it with a rough sketch, without and with its situation."""
    total, workers = config.load()["scoreboard"]["sketches"], config.load()["scoreboard"]["workers"]
    cuts = np.linspace(0, total, 4 * workers + 1).astype(int)
    with ProcessPoolExecutor(workers) as pool:
        found = [r for chunk in pool.map(_chunk, [(n, a, b) for a, b in zip(cuts, cuts[1:])]) for r in chunk]
    plain, asked = (np.array([r[i] for r in found]) for i in (0, 1))
    np.save(folder(n, "scoreboard") / "ranks.npy", np.stack([plain, asked]))
    draws = np.random.default_rng(config.load()["seed"]).integers(0, len(found), (2000, len(found)))
    gain = (asked <= 10).astype(float) - (plain <= 10)
    low, high = np.quantile(gain[draws].mean(1), [0.025, 0.975])
    kept = [r[2] for r in found]
    return {
        "sketches": len(found), "movement": float((plain <= 10).mean()), "situation": float((asked <= 10).mean()),
        "gain": [float(gain.mean()), float(low), float(high)],
        "kept": [sum(kept), len(kept)], "without_situation": sum(r[3] == 0 for r in found),
    }  # fmt: skip


def report(result: dict) -> str:
    verdict = lambda ok: "PASS" if ok else "FAIL"
    f, p = result["facts"], result["plays"]
    lines = [f"Facts right, against {f['snapshots']} snapshots from {f['games']} train and validation games"]
    for name, c in f["facts"].items():
        total = sum(c.values())
        share = c["right"] / total if total else 0
        lines.append(f"  {name:<30}{share:8.2%}  of {total:>6}   wrong {c['wrong']:>5}  unknown {c['unknown']:>5}   {verdict(total and share >= 0.99)}")
    lines.append("  also, not part of the pass: seconds to spawn against the snapshots' countdowns")
    for name, c in f["extra"].items():
        total = sum(c.values())
        if total:
            lines.append(f"  {name:<30}{c['right'] / total:8.2%}  of {total:>6}   wrong {c['wrong']:>5}  unknown {c['unknown']:>5}")
    lines.append(f"\nPlay found in the top 10, {p['sketches']} simulated sketches of validation games")
    lines.append(f"  movement alone                {p['movement']:8.1%}")
    lines.append(f"  movement and situation        {p['situation']:8.1%}")
    gain, low, high = p["gain"]
    lines.append(f"  gain {gain:+.1%}, 95% interval {low:+.1%} to {high:+.1%}   {verdict(low > 0)}")
    share = p["kept"][0] / p["kept"][1]
    lines.append("\nPlay kept by the situation filter")
    lines.append(f"  {p['kept'][0]} of {p['kept'][1]}   {share:.2%}   {verdict(share >= 0.99)}")
    return "\n".join(lines)


def run(n: int | None) -> None:
    with ProcessPoolExecutor(1) as beside:  # the two checks don't depend on each other
        checking = beside.submit(facts, n)
        found = plays(n)
        result = {"facts": checking.result(), "plays": found}
    (folder(n, "scoreboard") / "results.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(report(result))
