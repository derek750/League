"""Phase 1: measure what the feeds really contain. Changes nothing."""

import json
import random
from collections import Counter, defaultdict
from datetime import datetime

from ghostline import config
from ghostline.feed import assisters, game_events, player_positions, read_envelopes
from ghostline.parallel import run_all


def _seconds(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def _phase(clock: float) -> str:
    p = config.load()["phases"]
    return "early" if clock < p["early_end"] else "mid" if clock < p["mid_end"] else "late"


def profile_series(row: dict) -> dict:
    settings = config.load()["profile"]
    types, players, by_type, abilities = Counter(), Counter(), defaultdict(Counter), Counter()
    clocks, unit_kills, bounds, largest_step_back = Counter(), Counter(), {}, 0
    snapshots = defaultdict(dict)  # game -> clock -> positions
    wall = defaultdict(dict)  # game -> clock -> first timestamp seen
    changed = Counter()
    team_of, kills, falls, pauses, paused_at = {}, defaultdict(list), defaultdict(list), [], None
    end, previous, sessions = {}, {}, set()

    for ge in game_events(read_envelopes(config.data_dir() / row["file"])):
        kind, event = ge.event["type"], ge.event
        types[kind] += 1
        sessions.add(ge.session)
        if kind == "player-used-ability":
            abilities[event["target"]["id"].rsplit("-", 1)[-1]] += 1
        if kind == "series-paused-game":
            paused_at = _seconds(ge.occurred_at)
        if kind == "series-resumed-game" and paused_at is not None:
            pauses.append(_seconds(ge.occurred_at) - paused_at)
            paused_at = None
        if ge.game is None:
            continue
        for team in ge.game.get("teams") or []:
            for p in team.get("players") or []:
                team_of[ge.game_id, p["id"]] = team["id"]
                for u in p.get("unitKills") or []:
                    unit_kills[u["unitName"]] = 1
        if (ge.game.get("map") or {}).get("bounds"):
            b = ge.game["map"]["bounds"]
            bounds[ge.game_id] = (b["min"]["x"], b["min"]["y"], b["max"]["x"], b["max"]["y"])
        if kind == "team-won-game":
            end[ge.game_id] = ge.clock
        if ge.clock is None:
            continue

        found = player_positions(ge.game)
        if ge.clock > 0 and not event.get("includesFullState"):
            players[len(found)] += 1
            by_type[kind][len(found)] += 1
        clocks["negative"] += ge.clock < 0
        clocks["over 2 hours"] += ge.clock > 7200
        if 0 <= ge.clock <= 7200 and not event.get("includesFullState"):
            back = previous.get(ge.game_id, 0) - ge.clock
            clocks["backwards, plausible clock"] += back > 0
            largest_step_back = max(largest_step_back, back)
            previous[ge.game_id] = ge.clock
        if len(found) == 10 and 0 < ge.clock <= 7200:
            old = snapshots[ge.game_id].get(ge.clock)
            if old is not None:
                changed["repeat, same" if old == found else "repeat, moved"] += 1
            snapshots[ge.game_id][ge.clock] = found
            wall[ge.game_id].setdefault(ge.clock, _seconds(ge.occurred_at))
        if kind == "player-killed-player" and 0 < ge.clock < settings["dive_before_s"]:
            kills[ge.game_id].append((ge.clock, event["actor"]["id"], event["target"]["id"], assisters(event)))
        if _is_bot_tower(event):
            falls[ge.game_id].append((ge.clock, event["actor"]["id"], event["actor"]["type"]))

    gaps, drift, still = defaultdict(list), [], Counter()
    for game_id, snaps in snapshots.items():
        order = sorted(snaps)
        for a, b in zip(order, order[1:]):
            gaps[_phase(a)].append(b - a)
            drift.append((wall[game_id][b] - wall[game_id][a]) - (b - a))
            for pid, xy in snaps[b].items():
                still["still" if snaps[a].get(pid) == xy else "moved"] += 1

    return {
        "series": row["series_id"], "event": row["event"], "types": types, "players": players,
        "by_type": by_type, "abilities": abilities, "unit_kills": unit_kills, "clocks": clocks,
        "gaps": gaps, "drift": drift, "still": still, "changed": changed, "pauses": pauses,
        "bounds": Counter(bounds.values()), "sessions": len(sessions), "step_back": largest_step_back,
        "density": [len(s) / max(s) for g, s in snapshots.items() if end.get(g)],
        "dives": _dives(kills, falls, snapshots, team_of, settings),
    }  # fmt: skip


def _is_bot_tower(event: dict) -> bool:
    """A bot-lane tower or plate being destroyed."""
    target = str(event["target"]["id"])
    if event["action"] == "destroyed":
        return "turret-bot" in target
    return event["action"] == "completed" and target.startswith("destroyTurretPlateBot")


def _dives(kills, falls, snapshots, team_of, s) -> list[dict]:
    """Early bot dives, chosen from kill and tower events only, never from positions."""
    out = []
    for game_id, rows in kills.items():
        order = sorted(snapshots[game_id])
        for clock, killer, victim, helpers in rows:
            attackers = {killer, *helpers}
            victim_team = team_of.get((game_id, victim))
            fell = any(
                abs(t - clock) <= s["dive_tower_s"]
                and (actor if actor_type == "team" else team_of.get((game_id, actor))) != victim_team
                for t, actor, actor_type in falls[game_id]
                if t is not None
            )
            if len(attackers) < 3 or not fell:
                continue
            need = attackers | {victim}
            has = [c for c in order if abs(c - clock) <= s["near_kill_s"] and need <= snapshots[game_id][c].keys()]
            lead = [c for c in order if clock - s["lead_in_s"] <= c <= clock]
            edges = [clock - s["lead_in_s"], *lead, clock]
            out.append({
                "near": bool(has),
                "near_not_kill_second": any(c != clock for c in has),
                "near_before": any(c < clock for c in has),
                "lead_gap": max(b - a for a, b in zip(edges, edges[1:])),
            })  # fmt: skip
    return out


def _spread(values: list[float]) -> dict:
    v = sorted(values)
    at = lambda q: round(v[min(int(len(v) * q), len(v) - 1)], 1)
    total = sum(v) or 1
    return {
        "n": len(v), "p50": at(0.5), "p90": at(0.9), "p95": at(0.95), "p99": at(0.99), "max": v[-1],
        "over_5s_pct": round(100 * sum(x > 5 for x in v) / len(v), 1),
        "over_10s_pct": round(100 * sum(x >= 10 for x in v) / len(v), 1),
        "time_in_over_5s_pct": round(100 * sum(x for x in v if x > 5) / total, 1),
        "time_in_over_10s_pct": round(100 * sum(x for x in v if x >= 10) / total, 1),
    }  # fmt: skip


def _dive_summary(dives: list[dict]) -> dict:
    pct = lambda test: round(100 * sum(map(test, dives)) / len(dives))
    return {
        "n": len(dives),
        "position_within_5s_pct": pct(lambda d: d["near"]),
        "excluding_the_kill_second_pct": pct(lambda d: d["near_not_kill_second"]),
        "before_the_kill_pct": pct(lambda d: d["near_before"]),
        "no_gap_over_5s_in_lead_in_pct": pct(lambda d: d["lead_gap"] <= 5),
        "no_gap_over_10s_in_lead_in_pct": pct(lambda d: d["lead_gap"] <= 10),
    }


def summarise(results: list[dict]) -> dict:
    total = lambda key: sum((r[key] for r in results), Counter())
    present = Counter(t for r in results for t in r["types"])
    by_type = defaultdict(Counter)
    gaps, drift = defaultdict(list), []
    for r in results:
        for kind, c in r["by_type"].items():
            by_type[kind] += c
        for phase, g in r["gaps"].items():
            gaps[phase] += g
            gaps["all"] += g
        drift += r["drift"]
    density = sorted(d for r in results for d in r["density"])
    pauses = [p for r in results for p in r["pauses"]]
    return {
        "series": len(results),
        "event_types": {t: {"count": n, "series": present[t]} for t, n in total("types").most_common()},
        "players_with_position_per_event": dict(total("players")),
        "types_without_positions": {t: dict(c) for t, c in by_type.items() if c[10] != sum(c.values())},
        "ability_slots": dict(total("abilities")),
        "unit_kill_names": sorted(total("unit_kills")),
        "clock_oddities": dict(total("clocks")),
        "largest_plausible_step_back": max(r["step_back"] for r in results),
        "bounds": {str(k): n for k, n in total("bounds").items()},
        "sessions": dict(Counter(r["sessions"] for r in results)),
        "gaps": {p: _spread(g) for p, g in gaps.items()},
        "wall_minus_clock_drift": _spread([abs(d) for d in drift]),
        "pauses": _spread(pauses) if pauses else None,
        "repeats_in_same_second": dict(total("changed")),
        "player_steps": dict(total("still")),
        "share_of_seconds_with_snapshot": {q: round(density[int(len(density) * q)], 2) for q in (0.1, 0.5, 0.9)},
    }


def run(n: int | None) -> None:
    results = run_all(profile_series, config.pick_series(n), "profile")
    summary = summarise(results)
    settings = config.load()
    pool = [d for r in results for d in r["dives"]]
    if n is not None:  # the dive test needs more dives than a small sample holds
        everything = run_all(profile_series, config.pick_series(None), "dive test")
        pool = [d for r in everything for d in r["dives"]]
    sample = random.Random(settings["seed"]).sample(pool, min(settings["profile"]["dive_sample"], len(pool)))
    summary["dives_sample"], summary["dives_all"] = _dive_summary(sample), _dive_summary(pool)
    out = config.artifacts("profile") / f"summary_{n or 'all'}.json"
    out.write_text(json.dumps(summary, indent=1))
    print(f"wrote {out.relative_to(config.ROOT)}")
