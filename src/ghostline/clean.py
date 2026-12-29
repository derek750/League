"""Phase 2: turn the feeds into clean Parquet tables, logging everything dropped."""

import json
import re
import shutil
from collections import Counter, defaultdict

import polars as pl

from ghostline import config, roles
from ghostline.feed import (
    GameEvent, ReversalMatcher, SeriesState, assisters, game_events, is_reversal, player_positions, read_envelopes,
)  # fmt: skip
from ghostline.geometry import to_uv
from ghostline.parallel import run_all
from ghostline.positions import quality, split_segments

S, I, F, B = pl.String, pl.Int64, pl.Float64, pl.Boolean
SCHEMAS = {
    "games": {
        "series_id": S, "session": I, "game_id": S, "game_number": I, "event": S, "league": S, "stage": S,
        "scheduled_start": S, "started_at": S, "patch": S, "duration_s": I, "winner_team_id": S, "winner_side": S,
        "blue_team_id": S, "blue_team": S, "red_team_id": S, "red_team": S, "first_position_s": I, "snapshots": I,
        "bounds_min_x": F, "bounds_min_y": F, "bounds_max_x": F, "bounds_max_y": F,
    },
    "participants": {
        "series_id": S, "session": I, "game_id": S, "team_id": S, "side": S, "player_id": S, "player": S,
        "champion_id": S, "champion": S, "kills": I, "deaths": I, "assists": I,
    },
    "drafts": {
        "series_id": S, "session": I, "game_id": S, "order": I, "action": S, "team_id": S, "side": S,
        "champion_id": S, "champion": S, "player_id": S,
    },
    "events": {
        "series_id": S, "session": I, "game_id": S, "seq": I, "event_id": S, "occurred_at": S, "clock_s": I,
        "type": S, "kind": S, "team_id": S, "actor_type": S, "actor_id": S, "target_type": S, "target_id": S,
        "assist_ids": pl.List(S), "x": F, "y": F, "u": F, "v": F, "monster": S, "seconds": I,
        "blue_gold": I, "red_gold": I,
    },
    "positions": {
        "series_id": S, "session": I, "game_id": S, "player_id": S, "team_id": S, "side": S, "clock_s": I,
        "x": F, "y": F, "u": F, "v": F, "alive": B, "segment": I,
    },
    "gold": {  # one row each time a player's numbers change
        "series_id": S, "session": I, "game_id": S, "player_id": S, "clock_s": I, "earned": I, "money": I,
    },
    "items": {  # one row per change: how many of an item the player now holds
        "series_id": S, "session": I, "game_id": S, "player_id": S, "clock_s": I, "item_id": S, "item": S, "action": S,
        "quantity": I,
    },
    "dropped": {
        "table": S, "series_id": S, "session": I, "game_id": S, "reason": S, "ref": S, "rows": I,
    },
}  # fmt: skip

KINDS = [(re.compile(p), k) for p, k in (
    (r"killed-player$", "kill"),
    (r"destroyed-tower$", "tower"),
    (r"destroyed-fortifier$", "inhibitor"),
    (r"destroyed-base$", "nexus"),
    (r"completed-destroyTurretPlate", "plate"),
    (r"completed-slay(\w+Drake|ElderDragon|Dragon)$", "dragon"),
    (r"completed-slayBaron$", "baron"),
    (r"completed-slayRiftHerald$", "herald"),
    (r"completed-slayVoidGrub$", "grub"),
    (r"completed-slay\w*Atakhan$", "atakhan"),
    (r"completed-slayRiftScuttler", "scuttle"),
    (r"respawned-player$", "respawn"),
    (r"respawned-tower$", "tower_respawn"),
    (r"respawned-fortifier$", "inhibitor_respawn"),
    (r"used-ability$", "ultimate"),
    (r"game-respawned-[SAB]TierNPC$", "spawn"),
    (r"game-set-npcRespawnClock$", "countdown"),
)]  # fmt: skip


def kind_of(event_type: str) -> str:
    """What happened, in one word. Exactly one event per thing gets its kind."""
    if "multikilled" in event_type:
        return "other"
    return next((k for pattern, k in KINDS if pattern.search(event_type)), "other")


def countdown(event: dict) -> tuple[str, int]:
    """The monster and the seconds a respawn clock was set to."""
    (npc,) = event["actor"]["stateDelta"]["nonPlayerCharacters"]
    return npc["id"], npc["respawnClock"]["currentSeconds"]


def item_names(game: dict | None) -> dict[str, str]:
    """The names of the items in anyone's inventory in this view of the game."""
    return {
        item["id"]: item["name"]
        for team in (game or {}).get("teams") or []
        for player in team.get("players") or []
        for item in (player.get("inventory") or {}).get("items") or []
        if item.get("name")
    }


def player_gold(rows: list[GameEvent], end: int) -> list[tuple[str, int, int, int]]:
    """Each player's gold earned and unspent, at every second it changes. Snapshots are left out."""
    seen: dict[tuple[str, int], tuple[int, int]] = {}
    for g in sorted(rows, key=lambda g: (g.clock or 0, g.seq)):
        if g.event.get("includesFullState") or g.clock is None or g.clock > end:
            continue
        for team in g.game.get("teams") or []:
            for p in team.get("players") or []:
                if "totalMoneyEarned" in p and "money" in p:
                    seen[p["id"], max(g.clock, 0)] = (p["totalMoneyEarned"], p["money"])
    out, last = [], {}
    for (player, clock), now in sorted(seen.items()):
        if last.get(player) != now:
            out.append((player, clock, *now))
            last[player] = now
    return out


def item_changes(rows: list[GameEvent], end: int) -> list[tuple[str, int, str, str, int]]:
    """How many of an item a player holds after each event about it.

    Sold, used up and undone purchases carry no quantity, or the smaller one, so no event is undone here.
    """
    out = []
    for g in sorted(rows, key=lambda g: (g.clock or 0, g.seq)):
        actor, target = g.event["actor"], g.event["target"]
        if target["type"] != "item" or actor["type"] != "player" or g.clock is None or g.clock > end:
            continue
        action = g.event["type"].split("-")[1]  # player-{action}-item
        out.append((actor["id"], max(g.clock, 0), target["id"], action, (target.get("state") or {}).get("quantity", 0)))
    return out


def gold_earned(ge: GameEvent, side: dict[str, str]) -> tuple[int | None, int | None]:
    """All the gold blue and red have earned so far, spent or not, as this event says it.

    Full-state snapshots are left out: `ghostline scoreboard` grades the game state with them.
    """
    if ge.event.get("includesFullState"):
        return None, None
    earned = {side.get(t["id"]): t.get("totalMoneyEarned") for t in ge.game.get("teams") or []}
    return earned.get("blue"), earned.get("red")


class GameRecord:
    """Everything collected for one game while its feed streams past."""

    def __init__(self) -> None:
        self.events: list[GameEvent] = []
        self.snapshots: dict[int, dict[str, tuple[float, float]]] = {}  # clock -> positions
        self.vitals: list[tuple[int, int, str, bool]] = []  # clock, seq, player, alive afterwards
        self.structures: dict[str, tuple[float, float]] = {}
        self.team_of: dict[str, str] = {}
        self.item_names: dict[str, str] = {}
        self.dropped: Counter = Counter()  # snapshots not kept, by reason
        self.snapshots_seen = 0

    def add(self, ge: GameEvent) -> None:
        self.events.append(ge)
        self.item_names |= item_names(ge.game)
        event, target = ge.event, ge.event["target"]["id"]
        for s in ge.game.get("structures") or []:
            if s.get("position"):
                self.structures[s["id"]] = (s["position"]["x"], s["position"]["y"])
        for team in ge.game.get("teams") or []:
            for p in team.get("players") or []:
                self.team_of[p["id"]] = team["id"]
        kind = kind_of(event["type"])
        if kind in ("kill", "respawn") and ge.clock is not None:
            self.vitals.append((ge.clock, ge.seq, target, kind == "respawn"))

        found = player_positions(ge.game)
        if not found:
            return
        self.snapshots_seen += 1
        if ge.clock is None or ge.clock < 0:
            self.dropped["before the game clock started"] += 1
        elif event.get("includesFullState") or event["actor"]["type"] == "grid":
            self.dropped["carried by a feed or summary message, not a game event"] += 1
        else:
            if ge.clock in self.snapshots:
                self.dropped["repeat of the same game second"] += 1
            self.snapshots[ge.clock] = found

    def team_acting(self, event: dict) -> str | None:
        actor = event["actor"]
        return actor["id"] if actor["type"] == "team" else self.team_of.get(actor["id"])

    def credited(self, kill: dict) -> list[str]:
        """Assists on a kill. The feed sometimes credits the victim's own team by mistake."""
        victim_team = self.team_of.get(kill["target"]["id"])
        return [p for p in assisters(kill) if self.team_of.get(p) != victim_team]

    def cut_after(self, end: int) -> None:
        """Drop snapshots with an impossible clock, once the length of the game is known."""
        for clock in [c for c in self.snapshots if c > end]:
            del self.snapshots[clock]
            self.dropped["impossible game clock"] += 1

    def life_at(self) -> dict[int, dict[str, tuple[bool, int]]]:
        """Per snapshot, each player's alive flag and a count of deaths and respawns so far.

        Worked out in game-clock order, because some lines arrive a few seconds late.
        """
        alive, life, waiting = {}, Counter(), sorted(self.vitals, reverse=True)
        out = {}
        for clock in sorted(self.snapshots):
            while waiting and waiting[-1][0] <= clock:
                _, _, player, now_alive = waiting.pop()
                alive[player] = now_alive
                life[player] += 1
            out[clock] = {p: (alive.get(p, True), life[p]) for p in self.snapshots[clock]}
        return out


def clean_series(row: dict, meta: dict[str, dict]) -> dict:
    """Clean one series file into rows for every table."""
    records: dict[tuple[int, str], GameRecord] = defaultdict(GameRecord)
    states: dict[int, SeriesState] = defaultdict(SeriesState)
    matchers: dict[int, ReversalMatcher] = defaultdict(ReversalMatcher)
    undone: dict[str, str] = {}  # event id -> reason
    raw_events, outside = 0, Counter()
    for ge in game_events(read_envelopes(config.data_dir() / row["file"])):
        raw_events += 1
        states[ge.session].apply(ge.event)
        target = matchers[ge.session].add(ge.event, ge.game_id)
        if is_reversal(ge.event):
            undone[ge.event["id"]] = "reversal, applied" if target else "reversal with nothing to undo"
            if target:
                undone[target] = "undone by a later reversal"
        if ge.game_id is None:
            outside[ge.session] += 1
        else:
            records[ge.session, ge.game_id].add(ge)

    out = {name: [] for name in SCHEMAS}
    drop = lambda table, session, game, reason, n=1, ref=None: out["dropped"].append(
        (table, row["series_id"], session, game, reason, ref, n)
    )
    for session, n in outside.items():
        drop("events", session, None, "series or feed message, not part of a game", n)

    checks, evidence, snapshots_seen = [], {}, 0
    for (session, game_id), rec in records.items():
        snapshots_seen += rec.snapshots_seen
        final, info = states[session].game(game_id), meta.get(game_id)
        reason = None
        if game_id in states[session].rolled_back_games:
            reason = "game start was rolled back"
        elif info is None or final is None:
            reason = "draft only, game never played"
        elif info["session_valid"] != "True" or int(info["session"]) != session:
            reason = "session marked invalid by GRID"
        elif not rec.snapshots:
            reason = "no player positions"
        if reason:
            drop("games", session, game_id, reason)
            drop("events", session, game_id, reason, len(rec.events))
            drop("snapshots", session, game_id, reason, rec.snapshots_seen)
            continue
        clean_game(row, session, game_id, rec, final, info, undone, out, drop, checks, evidence)

    parts = config.artifacts(f"{row['out']}_parts")
    for name, schema in SCHEMAS.items():
        frame = pl.DataFrame(out[name], schema=schema, orient="row")
        frame.write_parquet(parts / f"{name}-{row['series_id']}.parquet")
    return {"raw_events": raw_events, "snapshots_seen": snapshots_seen, "checks": checks, "evidence": evidence}


def clean_game(row, session, game_id, rec, final, info, undone, out, drop, checks, evidence) -> None:
    key = (row["series_id"], session, game_id)
    side = {t["id"]: t["side"] for t in final["teams"]}
    names = {t["side"]: (t["id"], t["name"]) for t in final["teams"]}
    winner = next((t["id"] for t in final["teams"] if t.get("won")), None)
    end = max((g.clock for g in rec.events if g.event["type"] == "team-won-game" and g.clock is not None), default=None)
    if end is None:
        end = final["clock"]["currentSeconds"]
    rec.cut_after(end)
    for reason, n in rec.dropped.items():
        drop("snapshots", session, game_id, reason, n)

    # Events, in game-clock order because a few lines arrive some seconds late.
    typed = {(g.seq, g.event["actor"]["id"]) for g in rec.events if _typed_dragon(g.event["type"])}
    kept = []
    for g in rec.events:
        e = g.event
        reason = undone.get(e["id"])
        if reason is None and g.clock is not None and g.clock > end:
            reason = "impossible game clock"
        if reason is None and e["type"].endswith("completed-slayDragon") and (g.seq, e["actor"]["id"]) in typed:
            reason = "duplicate of the specific drake event"
        if reason:
            drop("events", session, game_id, reason, ref=e["id"])
        else:
            kept.append(g)
    kept.sort(key=lambda g: (g.clock if g.clock is not None else -1, g.seq))
    for g in kept:
        e, kind = g.event, kind_of(g.event["type"])
        actor, target = e["actor"], e["target"]
        spot = None
        if kind == "kill":
            spot = player_positions(g.game).get(target["id"])
        elif kind in ("tower", "inhibitor", "nexus", "tower_respawn", "inhibitor_respawn"):
            spot = rec.structures.get(target["id"])
        helpers = rec.credited(e) if kind == "kill" else []
        monster, seconds = countdown(e) if kind == "countdown" else (target["id"] if kind == "spawn" else None, None)
        if kind == "kill" and (wrong := len(assisters(e)) - len(helpers)):
            drop("assists", session, game_id, "credited to the victim's own team", wrong, e["id"])
        out["events"].append((
            *key, g.seq, e["id"], g.occurred_at, g.clock, e["type"], kind, rec.team_acting(e), actor["type"],
            actor["id"], target["type"], target["id"], helpers,
            *(spot or (None, None)), *(to_uv(*spot) if spot else (None, None)), monster, seconds,
            *gold_earned(g, side),
        ))  # fmt: skip

    # Positions: observed only, one per player per game second.
    clocks, life = sorted(rec.snapshots), rec.life_at()
    on_map = {p for c in clocks for p in rec.snapshots[c]}
    for player in sorted(on_map):
        track = [(c, *rec.snapshots[c][player], life[c][player][1]) for c in clocks if player in rec.snapshots[c]]
        team = rec.team_of[player]
        for (c, x, y, _), segment in zip(track, split_segments(track)):
            out["positions"].append((*key, player, team, side[team], c, x, y, *to_uv(x, y), life[c][player][0], segment))

    for player, clock, earned, money in player_gold(rec.events, end):
        out["gold"].append((*key, player, clock, earned, money))
    names_of = rec.item_names | item_names({"teams": final["teams"]})
    for player, clock, item, action, quantity in item_changes(rec.events, end):
        out["items"].append((*key, player, clock, item, names_of.get(item), action, quantity))

    # Participants and draft, from the final state.
    champion_player = {}
    for t in final["teams"]:
        for p in t["players"]:
            if p["id"] not in on_map:
                drop("participants", session, game_id, "listed on the roster but never on the map", ref=p["id"])
                continue
            champion_player[t["id"], p["character"]["id"]] = p["id"]
            out["participants"].append((
                *key, t["id"], t["side"], p["id"], p["name"], p["character"]["id"], p["character"]["name"],
                p["kills"], p["deaths"], p["killAssistsGiven"],
            ))  # fmt: skip
    for order, a in enumerate(sorted(final.get("draftActions") or [], key=lambda a: a["sequenceNumber"]), 1):
        team, champion = a["drafter"]["id"], a["draftable"]
        played_by = champion_player.get((team, champion["id"])) if a["type"] == "pick" else None
        out["drafts"].append((*key, order, a["type"], team, side.get(team), champion["id"], champion["name"], played_by))

    bounds = final["map"]["bounds"]
    out["games"].append((
        *key, int(info["game_number"]), row["event"], row["event"].split(" - ")[0], row["stage"],
        row["scheduled_start"], info["started_at"], info["patch"], end, winner, side.get(winner),
        *names["blue"], *names["red"], clocks[0], len(clocks),
        bounds["min"]["x"], bounds["min"]["y"], bounds["max"]["x"], bounds["max"]["y"],
    ))  # fmt: skip
    checks.append({"series": row["series_id"], "game": game_id, **reconcile(kept, final, rec, info, winner)})
    evidence.update(role_evidence(game_id, final, rec, life, on_map))


def _typed_dragon(event_type: str) -> bool:
    return kind_of(event_type) == "dragon" and not event_type.endswith("slayDragon")


def reconcile(kept: list[GameEvent], final: dict, rec: GameRecord, info: dict, winner: str | None) -> dict[str, bool]:
    """Does replaying the kept events give the same result as the final state?"""
    kills, deaths, helps, towers, objectives = Counter(), Counter(), Counter(), Counter(), defaultdict(Counter)
    nexus_team = None
    for g in kept:
        e, kind = g.event, kind_of(g.event["type"])
        actor, target = e["actor"], e["target"]["id"]
        team = rec.team_acting(e)
        if kind == "kill":
            kills[actor["id"]] += 1
            deaths[target] += 1
            helps.update(rec.credited(e))
        elif kind in ("tower", "tower_respawn"):
            towers[target] += 1 if kind == "tower" else -1  # nexus towers respawn
        elif kind in ("dragon", "baron", "herald", "grub", "atakhan"):
            objectives[kind][team] += 1
        elif kind == "nexus":
            nexus_team = team
    players = [p for t in final["teams"] for p in t["players"]]

    def final_count(team: dict, kind: str) -> int:
        return sum(
            o["completionCount"]
            for o in team.get("objectives") or []
            if o["id"] != "slayDragon" and kind_of(f"team-completed-{o['id']}") == kind
        )

    down = {s["id"] for s in final.get("structures") or [] if s["type"] == "tower" and s["destroyed"]}
    result = {
        "kills": all(kills[p["id"]] == p["kills"] for p in players),
        "deaths": all(deaths[p["id"]] == p["deaths"] for p in players),
        "assists": all(helps[p["id"]] == p["killAssistsGiven"] for p in players),
        "towers": {t for t, n in towers.items() if n > 0} == down,
        "winner matches games.csv": winner is not None and winner == info["winner_team_id"],
        "winner took the nexus": nexus_team == winner,
        "ten players on the map": len({p for s in rec.snapshots.values() for p in s}) == 10,
    }
    for kind in ("dragon", "baron", "herald", "grub", "atakhan"):
        result[kind] = all(objectives[kind][t["id"]] == final_count(t, kind) for t in final["teams"])
    return result


def role_evidence(game_id, final, rec, life, on_map) -> dict:
    window = config.load()["roles"]
    out = {}
    for t in final["teams"]:
        players = [p for p in t["players"] if p["id"] in on_map]
        ev = roles.TeamEvidence()
        for p in players:
            farm = {u["unitName"]: u["count"] for u in p.get("unitKills") or []}
            ev.lane_farm[p["id"]], ev.jungle_farm[p["id"]] = farm.get("minion", 0), farm.get("neutralMinion", 0)
        for c, found in rec.snapshots.items():
            if window["start_s"] <= c <= window["end_s"]:
                ev.add({p["id"]: found[p["id"]] for p in players if p["id"] in found and life[c][p["id"]][0]})
        out[game_id, t["id"]] = ([p["id"] for p in players], ev)
    return out


class _Work:
    """Picklable worker that carries the games.csv lookup."""

    def __init__(self, meta: dict[str, dict], out: str) -> None:
        self.meta, self.out = meta, out

    def __call__(self, row: dict) -> dict:
        return clean_series({**row, "out": self.out}, self.meta)


def run(n: int | None) -> None:
    name = "clean" if n is None else f"clean_{n}"
    out = config.artifacts(name)
    parts = config.artifacts(f"{name}_parts")
    meta = {g["game_id"]: g for g in config.read_table("meta/games.csv")}
    results = run_all(_Work(meta, name), config.pick_series(n), "clean")

    evidence = {k: v for r in results for k, v in r["evidence"].items()}
    assigned = roles.assign(evidence)
    role_rows = [(g, p, *found) for (g, _), players in assigned.items() for p, found in players.items()]
    role_table = pl.DataFrame(
        role_rows, schema={"game_id": S, "player_id": S, "role": S, "role_confidence": F, "role_from_game_alone": S}, orient="row"
    )  # fmt: skip
    for table in SCHEMAS:
        frame = pl.scan_parquet(parts / f"{table}-*.parquet")
        if table == "participants":
            frame = frame.join(role_table.lazy(), on=["game_id", "player_id"], how="left", maintain_order="left")
        frame.sink_parquet(out / f"{table}.parquet")
    shutil.rmtree(parts)

    dropped = pl.read_parquet(out / "dropped.parquet").group_by("table", "reason").agg(pl.col("rows").sum())
    seconds = pl.read_parquet(out / "games.parquet")["duration_s"].sum()
    checks = [c for r in results for c in r["checks"]]
    summary = {
        "series": len(results),
        "raw_events": sum(r["raw_events"] for r in results),
        "raw_snapshots": sum(r["snapshots_seen"] for r in results),
        "rows": {t: pl.scan_parquet(out / f"{t}.parquet").select(pl.len()).collect().item() for t in SCHEMAS},
        "dropped": {f"{t}: {why}": n for t, why, n in sorted(dropped.iter_rows())},
        "positions": quality(pl.scan_parquet(out / "positions.parquet"), seconds * 10),
        "checks": {k: sum(c[k] for c in checks) for k in checks[0] if k not in ("series", "game")},
        "games_checked": len(checks),
        "failed": [c for c in checks if not all(v for k, v in c.items() if k not in ("series", "game"))],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(f"wrote {out.relative_to(config.ROOT)}: " + json.dumps({k: v for k, v in summary.items() if k != "failed"}))
