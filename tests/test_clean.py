"""End to end on a small made-up series: every awkward case in one feed."""

import json

import polars as pl
import pytest
import zstandard

from ghostline import clean, config
from ghostline.clean import item_changes, player_gold
from ghostline.feed import GameEvent

BLUE, RED = [f"b{i}" for i in range(5)], [f"r{i}" for i in range(5)]
START = {p: (1000 + 100 * i, 1000) for i, p in enumerate(BLUE)} | {p: (13000 + 100 * i, 13000) for i, p in enumerate(RED)}


class Feed:
    """Builds envelopes in the shape of the real feed."""

    def __init__(self):
        self.lines, self.seq, self.n = [], 0, 0

    def add(self, kind, actor=("game", "g1"), target=("game", "g1"), clock=None, game="g1", moved=None, **more):
        self.seq, self.n = self.seq + 1, self.n + 1
        event = {
            "id": f"e{self.n}", "type": f"{actor[0]}-{kind}-{target[0]}", "action": kind, "includesFullState": False,
            "actor": {"type": actor[0], "id": actor[1]}, "target": {"type": target[0], "id": target[1]},
        }  # fmt: skip
        if clock is not None:
            event["seriesState"] = {"games": [view(game, clock, {**START, **(moved or {})})]}
        self.lines.append({"sequenceNumber": self.seq, "occurredAt": "2025-01-01T00:00:00Z", "events": [event | more]})
        return event["id"]

    def full(self, *games, valid=True):
        self.add("ended", ("series", "s"), ("game", "g1"), includesFullState=True, seriesState={"valid": valid, "games": list(games)})

    def restart(self):
        self.seq = 0

    def write(self, path):
        path.write_bytes(zstandard.compress("\n".join(json.dumps(line) for line in self.lines).encode()))


def view(game, clock, at):
    team = lambda id, ps: {"id": id, "totalMoneyEarned": {"B": 700, "R": 500}[id], "players": [{"id": p, "position": dict(zip("xy", at[p]))} for p in ps]}
    return {"id": game, "clock": {"currentSeconds": clock}, "teams": [team("B", BLUE), team("R", RED)]}


def final(game, kills, deaths, assists, dragons=0, bench=()):
    def team(id, side, ps):
        players = [
            {"id": p, "name": p, "character": {"id": f"c-{p}", "name": f"C-{p}"}, "kills": kills.get(p, 0),
             "deaths": deaths.get(p, 0), "killAssistsGiven": assists.get(p, 0), "unitKills": []}
            for p in ps
        ]  # fmt: skip
        objectives = [{"id": "slayDragon", "completionCount": dragons}, {"id": "slayCloudDrake", "completionCount": dragons}]
        return {"id": id, "name": id, "side": side, "won": side == "blue", "players": players, "objectives": objectives if side == "blue" else []}

    return {
        "id": game, "clock": {"currentSeconds": 100}, "structures": [],
        "map": {"bounds": {"min": {"x": 0, "y": 0}, "max": {"x": 1, "y": 1}}},
        "teams": [team("B", "blue", BLUE + list(bench)), team("R", "red", RED)],
        "draftActions": [
            {"id": "d1", "sequenceNumber": 1, "type": "pick", "drafter": {"id": "B"}, "draftable": {"id": "c-b0", "name": "C-b0"}}
        ],
    }  # fmt: skip


@pytest.fixture
def tables(tmp_path, monkeypatch):
    feed, player = Feed(), lambda p: ("player", p)
    feed.add("started", ("grid", "x"), ("feed", "x"))
    feed.lines[0]["events"][0]["type"] = "grid-started-feed"
    feed.add("purchased", player("b0"), ("item", "i"), clock=-5)
    feed.add("purchased", player("b0"), ("item", "i"), clock=10)
    feed.add("!purchased", player("b0"), ("item", "i"), clock=10, moved={"b0": (1100, 1000)})
    feed.add("purchased", player("b1"), ("item", "i"), clock=14)
    helpers = {"game": {"killAssistsReceivedFromPlayer": [{"id": "a", "playerId": "b2"}, {"id": "v", "playerId": "r0"}]}}
    kill = feed.add("killed", player("b1"), player("r0"), clock=20)
    feed.lines[-1]["events"][0]["actor"]["stateDelta"] = helpers
    feed.add("purchased", player("b1"), ("item", "late"), clock=18)  # arrives late
    feed.add("respawned", ("game", "g1"), player("r0"), clock=23)
    feed.add("completed", player("b1"), ("slayCloudDrake", "slayCloudDrake"), clock=60)
    pair = {**feed.lines[-1]["events"][0], "id": "generic", "type": "player-completed-slayDragon"}
    feed.lines[-1]["events"].insert(0, pair)
    feed.add("lost", player("b1"), ("statusEffect", "z"), clock=99_999_999)
    clock_id = ("npcRespawnClock", "c1")
    npc = {"id": "cloudDrake", "respawnClock": {"currentSeconds": 300}}
    feed.add("set", ("game", "g1"), clock_id, clock=60)
    feed.lines[-1]["events"][0]["actor"]["stateDelta"] = {"nonPlayerCharacters": [npc]}
    feed.add("respawned", ("game", "g1"), ("ATierNPC", "cloudDrake"), clock=60)
    feed.add("destroyed", player("b1"), ("base", "red-nexus"), clock=100)
    feed.add("won", ("team", "B"), ("game", "g1"), clock=100)
    feed.full(final("g1", {"b1": 1}, {"r0": 1}, {"b2": 1}, dragons=1, bench=["sub"]))
    feed.restart()
    feed.add("purchased", player("b0"), ("item", "i"), clock=5, game="g2")
    feed.full(final("g2", {}, {}, {}), valid=False)

    (tmp_path / "lol").mkdir()
    (tmp_path / "lol" / "series.csv").write_text("series_id\n")
    feed.write(tmp_path / "lol" / "s.zst")
    monkeypatch.setenv("STL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "artifacts", lambda *parts: tmp_path)
    info = {"game_number": "1", "started_at": "", "patch": "15.1", "winner_team_id": "B"}
    meta = {"g1": {**info, "session": "1", "session_valid": "True"}, "g2": {**info, "session": "2", "session_valid": "False"}}
    row = {"series_id": "s", "file": "lol/s.zst", "event": "LCK - Cup", "stage": "", "scheduled_start": "", "out": "t"}
    result = clean.clean_series(row, meta)
    return result, {name: pl.read_parquet(tmp_path / f"{name}-s.parquet") for name in clean.SCHEMAS}, kill


def reasons(tables, table):
    dropped = tables["dropped"].filter(table=table)
    return dict(dropped.group_by("reason").agg(pl.col("rows").sum()).iter_rows())


def test_invalid_second_session_is_dropped_on_its_own(tables):
    _, t, _ = tables
    assert t["games"]["game_id"].to_list() == ["g1"]
    assert reasons(t, "games") == {"session marked invalid by GRID": 1}


def test_every_raw_row_is_kept_or_logged(tables):
    result, t, _ = tables
    logged = lambda name: t["dropped"].filter(table=name)["rows"].sum()
    assert result["raw_events"] == t["events"].height + logged("events")
    assert result["snapshots_seen"] == t["games"]["snapshots"].sum() + logged("snapshots")


def test_events_drop_undone_duplicate_and_impossible_rows(tables):
    _, t, _ = tables
    why = reasons(t, "events")
    assert why["undone by a later reversal"] == why["reversal, applied"] == 1
    assert why["duplicate of the specific drake event"] == 1
    assert why["impossible game clock"] == 1
    assert t["events"].filter(kind="dragon")["type"].to_list() == ["player-completed-slayCloudDrake"]
    assert t["events"]["clock_s"].is_sorted()


def test_final_state_reconciles(tables):
    result, _, _ = tables
    assert [k for k, v in result["checks"][0].items() if v is False] == []


def test_positions_are_observed_only_with_death_breaking_the_track(tables):
    _, t, _ = tables
    b0 = t["positions"].filter(player_id="b0")
    assert b0["clock_s"].to_list() == [10, 14, 18, 20, 23, 60, 100]
    assert b0["x"][0] == 1100  # the last view of a repeated second wins
    assert b0["segment"].to_list() == [0, 0, 0, 0, 0, 1, 2]
    r0 = t["positions"].filter(player_id="r0")
    assert r0["alive"].to_list() == [True, True, True, False, True, True, True]
    assert r0["segment"].to_list() == [0, 0, 0, 1, 2, 3, 4]


def test_bench_player_is_logged_not_kept(tables):
    _, t, _ = tables
    assert t["participants"].height == 10
    assert reasons(t, "participants") == {"listed on the roster but never on the map": 1}


def test_pick_is_joined_to_the_player_by_id(tables):
    _, t, _ = tables
    assert t["drafts"].select("order", "action", "side", "player_id").rows() == [(1, "pick", "blue", "b0")]


def test_kill_keeps_its_assists_and_the_victims_position(tables):
    _, t, kill = tables
    row = t["events"].filter(event_id=kill).row(0, named=True)
    assert (row["assist_ids"], row["x"], row["y"]) == (["b2"], 13000, 13000)
    assert reasons(t, "assists") == {"credited to the victim's own team": 1}


def test_countdowns_and_spawns_keep_the_monster_and_seconds(tables):
    _, t, _ = tables
    kept = t["events"].filter(pl.col("kind").is_in(["countdown", "spawn"])).select("kind", "monster", "seconds")
    assert kept.rows() == [("countdown", "cloudDrake", 300), ("spawn", "cloudDrake", None)]


def test_events_keep_the_gold_each_side_has_earned_but_not_from_snapshots(tables):
    _, t, _ = tables
    gold = t["events"].select("type", "blue_gold", "red_gold")
    assert set(gold.filter(pl.col("type") != "series-ended-game").rows()) - {(k, 700, 500) for k in gold["type"]} == set()
    line = {"id": "g1", "teams": [{"id": "R", "totalMoneyEarned": 1}, {"id": "B", "totalMoneyEarned": 2}]}
    said = lambda full: clean.GameEvent(1, 1, "", {"includesFullState": full}, "g1", line, 5)
    assert clean.gold_earned(said(False), {"B": "blue", "R": "red"}) == (2, 1)
    assert clean.gold_earned(said(True), {"B": "blue", "R": "red"}) == (None, None)


def test_an_inhibitor_coming_back_has_its_own_kind():
    assert clean.kind_of("game-respawned-fortifier") == "inhibitor_respawn"


def test_gold_is_kept_only_when_it_changes_and_never_from_snapshots():
    def row(seq, clock, earned, full=False):
        game = {"teams": [{"players": [{"id": "p", "totalMoneyEarned": earned, "money": 0}]}]}
        return GameEvent(session=1, seq=seq, occurred_at="", event={"includesFullState": full}, game_id="g", game=game, clock=clock)

    rows = [row(1, 5, 500), row(2, 6, 500), row(3, 7, 900, full=True), row(4, 8, 520), row(5, 200, 999)]
    assert player_gold(rows, end=100) == [("p", 5, 500, 0), ("p", 8, 520, 0)]


def test_an_item_event_without_a_quantity_means_none_are_left():
    def row(seq, state):
        event = {"type": "player-lost-item", "actor": {"type": "player", "id": "p"}, "target": {"type": "item", "id": "i", "state": state}}
        return GameEvent(session=1, seq=seq, occurred_at="", event=event, game_id="g", game={}, clock=seq)

    assert item_changes([row(1, {"quantity": 2}), row(2, {})], end=100) == [("p", 1, "i", "lost", 2), ("p", 2, "i", "lost", 0)]
