"""Every game the viewer can show, read from the cleaned tables and the timeline."""

import json
import re

import numpy as np
import polars as pl

from ghostline import art, config, stats
from ghostline.api import rules
from ghostline.api.schemas import (
    Bag, Building, CampRules, Clip, ClipEvent, Countdown, GameSummary, HudState, ItemInfo, LibraryGame, MinionRules, Outage, Pick, Player, PlayerState, Purse, Team, TeamInfo, TeamState, Track, Walk,
)  # fmt: skip
from ghostline.geometry import mirror_uv, to_uv
from ghostline.inventory import Inventory
from ghostline.roles import ROLES
from ghostline.sketch import slot as timeline_slot
from ghostline.windows import MISSING, Timeline, folder

SHOWN = ("kill", "tower", "tower_respawn", "plate", "inhibitor", "nexus", "dragon", "baron", "herald", "grub", "atakhan", "respawn", "ultimate", "level", "scuttle")  # fmt: skip
COUNTED = {
    "kill": "kills", "tower": "towers", "plate": "plates", "inhibitor": "inhibitors", "baron": "barons",
    "herald": "heralds", "grub": "grubs", "atakhan": "atakhans",
}  # fmt: skip


class UnknownGame(KeyError):
    """No game has this id."""


# Cleaning fills gaps up to 5 s. The viewer also glides across these longer ones, marked as estimates.
GLIDE_S = 10


class Library:
    def __init__(self, n: int | str | None) -> None:
        self.n = n
        data, clean = folder(n, "windows"), folder(n, "clean")
        self.timeline = Timeline.load(data)
        self.games = pl.read_parquet(data / "games.parquet")
        self.windows = pl.read_parquet(data / "windows.parquet")
        self.players = pl.read_parquet(clean / "participants.parquet")
        level_up = pl.col("type") == "player-completed-increaseLevel"  # cleaning files these under "other"
        kind = pl.when(level_up).then(pl.lit("level")).otherwise(pl.col("kind")).alias("kind")
        self.events = pl.read_parquet(clean / "events.parquet").with_columns(kind).filter(pl.col("kind").is_in(SHOWN))
        self._rows = {g["game_id"]: g for g in self.games.iter_rows(named=True)}
        cooldowns = art.folder() / "ults.json"
        self.ult_cooldowns = json.loads(cooldowns.read_text()) if cooldowns.exists() else {}
        numbers = art.folder() / "stats.json"
        self.stats = json.loads(numbers.read_text()) if numbers.exists() else {}
        # Tables cleaned before gold and items were kept don't have these files.
        optional = lambda name: pl.read_parquet(clean / f"{name}.parquet") if (clean / f"{name}.parquet").exists() else None
        self.gold, self.items = optional("gold"), optional("items")

    def summaries(self, text: str = "", limit: int = 100) -> list[GameSummary]:
        """Newest games first. Every word of text must appear in the teams, event, date or patch."""
        words = text.lower().split()
        versions = {v for word in words if (v := rules.patch_number(word))}
        terms = [word for word in words if not rules.patch_number(word) and not (versions and word == "patch")]
        found = []
        for g in reversed(self._rows.values()):
            if versions and rules.patch_number(g["patch"]) not in versions:
                continue
            about = " ".join(str(g[c]) for c in ("blue_team", "red_team", "event", "scheduled_start", "patch")).lower()
            if all(word in about for word in terms):
                found.append(self.summary(g["game_id"]))
                if len(found) == limit:
                    break
        return found

    def catalog(self) -> list[LibraryGame]:
        """All games with picks in role order, without opening any replay tracks."""
        picks: dict[tuple[str, str], list[Pick]] = {}
        for game, side, player, champion, role in self.players.select("game_id", "side", "player", "champion", "role").iter_rows():
            picks.setdefault((game, side), []).append(Pick(player=player, champion=champion, role=role))
        for lineup in picks.values():
            lineup.sort(key=lambda pick: ROLES.index(pick.role))
        return [
            LibraryGame(
                **self.summary(game).model_dump(),
                blue_picks=picks.get((game, "blue"), []),
                red_picks=picks.get((game, "red"), []),
            )
            for game in reversed(self._rows)
        ]

    def summary(self, game_id: str) -> GameSummary:
        g = self._game(game_id)
        return GameSummary(
            id=game_id, event=g["event"], league=g["league"], date=g["scheduled_start"][:10], patch=g["patch"],
            game_number=g["game_number"], duration_s=g["duration_s"], blue=g["blue_team"], red=g["red_team"],
            winner_side=g["winner_side"],
        )  # fmt: skip

    def offset(self, game_id: str) -> int:
        """The timeline row at which this game starts."""
        return self._game(game_id)["offset"]

    def clip(self, game_id: str, start: int = 0, end: int | None = None, view: int = 0) -> Clip:
        """Part of a game as one side sees it. In view 1 red is us, and the map is mirrored."""
        g = self._game(game_id)
        last = g["duration_s"]
        start = min(max(start, 0), last)
        end = last if end is None else min(max(end, start), last)
        us, them = ("red", "blue") if view else ("blue", "red")
        team_of: dict[str, Team] = {g[f"{us}_team_id"]: "us", g[f"{them}_team_id"]: "them"}
        roster = self.players.filter(pl.col("game_id") == game_id).to_dicts()
        roster.sort(key=lambda p: (p["side"] != us, ROLES.index(p["role"])))
        slots = {p["player_id"]: i for i, p in enumerate(roster)}
        events = self.events.filter(pl.col("game_id") == game_id, pl.col("clock_s").is_between(0, last)).sort("clock_s", "seq").to_dicts()
        shown = [_event(e, team_of, slots, view) for e in events]
        rule = rules.for_patch(g["patch"])
        size = to_uv(1, 0)[0] - to_uv(0, 0)[0]
        patch = stats.nearest(list(self.stats), g["patch"]) if g["patch"] else None
        numbers = self.stats.get(patch, {"champions": {}, "items": {}})
        recipes = {name: item["from"] for name, item in numbers["items"].items()}
        bags = self._bags(game_id, slots, start, end, recipes)
        carried = {name for player in bags for bag in player for name in bag.items}
        return Clip(
            game=self.summary(game_id), view=view, start=start, end=end,
            us=self._team(g, us), them=self._team(g, them),
            walk=_walk(),
            players=[Player(team="us" if p["side"] == us else "them", role=p["role"], name=p["player"], champion=p["champion"],
                            base=numbers["champions"].get(art.slug(p["champion"]), {}),
                            ult_cooldowns=self.ult_cooldowns.get(art.slug(p["champion"]), [])) for p in roster],
            tracks=[
                self._track(g["offset"], start, end, view, slot, [e.t - start for e in shown if e.kind == "respawn" and e.target == slot and start <= e.t <= end])
                for slot in range(10)
            ],
            events=[e for e in shown if start <= e.t <= end and e.kind not in ("level", "scuttle")],  # these only feed the HUD and map
            hud=_hud(shown, start, end),
            buildings=_buildings(events, us, view, rule),
            timer_patch=".".join(map(str, rule["from"])) if rule else None,
            countdowns=_countdowns(shown, rule),
            camps=CampRules(**rule["camps"]) if rule else None,
            scuttles=_scuttles(shown, rule),
            minions=MinionRules(**rule["minions"] | {"speed": rule["minions"]["speed"] * size}) if rule else None,
            purses=self._purses(game_id, slots, start, end), bags=bags, stats_patch=patch,
            items={name: ItemInfo(**numbers["items"][name]) for name in sorted(carried) if name in numbers["items"]},
        )  # fmt: skip

    def _purses(self, game_id: str, slots: dict[str, int], start: int, end: int) -> list[Purse]:
        if self.gold is None:
            return []
        out = [Purse(t=[], earned=[], money=[]) for _ in range(10)]
        rows = self.gold.filter(pl.col("game_id") == game_id, pl.col("clock_s") <= end).sort("clock_s")
        for player, t, earned, money in rows.select("player_id", "clock_s", "earned", "money").iter_rows():
            if player in slots:
                purse = out[slots[player]]
                if t <= start:  # only the last value before the clip matters
                    purse.t, purse.earned, purse.money = [], [], []
                purse.t.append(t)
                purse.earned.append(earned)
                purse.money.append(money)
        return out

    def _bags(self, game_id: str, slots: dict[str, int], start: int, end: int, recipes: dict[str, list[str]]) -> list[list[Bag]]:
        if self.items is None or not recipes:
            return []
        out: list[list[Bag]] = [[] for _ in range(10)]
        held = [Inventory(recipes) for _ in range(10)]
        rows = self.items.filter(pl.col("game_id") == game_id, pl.col("clock_s") <= end, pl.col("item").is_not_null())
        for player, t, name, action, quantity in rows.sort("clock_s", maintain_order=True).select("player_id", "clock_s", "item", "action", "quantity").iter_rows():
            if player not in slots:
                continue
            slot = slots[player]
            held[slot].apply(action, name, quantity)
            now = Bag(t=max(t, start), items=held[slot].items())
            if out[slot] and out[slot][-1].t == now.t:
                out[slot][-1] = now
            else:
                out[slot].append(now)
        return out

    def _game(self, game_id: str) -> dict:
        if game_id not in self._rows:
            raise UnknownGame(game_id)
        return self._rows[game_id]

    def _team(self, g: dict, side: str) -> TeamInfo:
        earlier = self.games.filter(
            pl.col("series_id") == g["series_id"], pl.col("game_number") < g["game_number"], pl.col("winner_team_id") == g[f"{side}_team_id"]
        )
        return TeamInfo(name=g[f"{side}_team"], side=side, series_wins=earlier.height)

    def _track(self, offset: int, start: int, end: int, view: int, slot: int, respawns: list[int]) -> Track:
        part, j = slice(offset + start, offset + end + 1), timeline_slot(view, *divmod(slot, len(ROLES)))
        uv, source, alive = self.timeline.uv[part, j].astype(float), self.timeline.state[part, j], self.timeline.alive[part, j]
        known = source != MISSING
        c = config.load()["clean"]
        walk = _walk()
        near = np.hypot(*np.diff(uv, axis=0).T) <= walk.speed + walk.slack
        joins = [*(known[1:] & known[:-1] & alive[1:] & alive[:-1] & near).tolist(), False]
        spots = [(mirror_uv(*p) if view else tuple(p)) if k else (None, None) for p, k in zip(uv.tolist(), known)]
        return Track(
            u=[None if u is None else round(u, 4) for u, _ in spots], v=[None if v is None else round(v, 4) for _, v in spots],
            source=source.tolist(), alive=[bool(a) if k else None for a, k in zip(alive, known)], joins=joins, respawns=respawns,
        )  # fmt: skip


def _walk() -> Walk:
    c = config.load()["clean"]
    per_unit = to_uv(1, 0)[0] - to_uv(0, 0)[0]
    return Walk(speed=c["jump_speed"] * per_unit, slack=c["jump_slack"] * per_unit, gap_s=GLIDE_S)


def empty_map() -> list[Building]:
    """Every building standing, with blue as us, for scenes that start from nothing."""
    return _buildings([], "blue", 0, None)


def _event(e: dict, team_of: dict[str, Team], slots: dict[str, int], view: int) -> ClipEvent:
    u, v = e["u"], e["v"]
    if view and u is not None:
        u, v = mirror_uv(u, v)
    found = {"dragon": r"slay(\w+?)(?:Drake|Dragon)$", "scuttle": r"Scuttler(Top|Bot)$"}.get(e["kind"])
    detail = re.search(found, e["type"]) if found else None
    return ClipEvent(
        t=e["clock_s"], kind=e["kind"], team=team_of.get(e["team_id"]), actor=slots.get(e["actor_id"]), target=slots.get(e["target_id"]),
        assists=[slots[a] for a in e["assist_ids"] or [] if a in slots], detail=detail[1].lower() if detail else None, u=u, v=v,
    )  # fmt: skip


def _hud(events: list[ClipEvent], start: int, end: int) -> list[HudState]:
    """The score at the start, then again after every second that changes it."""
    now = HudState(t=start, us=TeamState(), them=TeamState(), players=[PlayerState() for _ in range(10)])
    out = [now]
    for e in events:
        if e.t > end:
            break
        after = now.model_copy(deep=True)
        if e.team and e.kind in COUNTED:
            team = getattr(after, e.team)
            setattr(team, COUNTED[e.kind], getattr(team, COUNTED[e.kind]) + 1)
        if e.team and e.kind == "dragon":
            getattr(after, e.team).dragons.append(e.detail or "dragon")
        if e.kind == "kill":
            for slot, count in ((e.actor, "kills"), (e.target, "deaths"), *((a, "assists") for a in e.assists)):
                if slot is not None:
                    setattr(after.players[slot], count, getattr(after.players[slot], count) + 1)
        if e.kind == "ultimate" and e.actor is not None:
            after.players[e.actor].ultimates += 1
            after.players[e.actor].ult_at = e.t
        if e.kind == "level" and e.actor is not None:
            after.players[e.actor].level += 1
        if after == now:
            continue
        after.t = max(e.t, start)
        if after.t == now.t:
            out[-1] = after
        else:
            out.append(after)
        now = after
    return out


def _buildings(events: list[dict], us: str, view: int, rule: dict | None) -> list[Building]:
    """Every tower, inhibitor and nexus, with when it was down."""
    down: dict[str, list[Outage]] = {}
    for e in events:
        kind = "tower" if e["kind"] == "tower_respawn" else e["kind"]
        if kind not in ("tower", "inhibitor", "nexus") or e["x"] is None:
            continue
        name = rules.building_at(kind, e["x"], e["y"])
        if name is None:
            continue
        outages = down.setdefault(name, [])
        if e["kind"] == "tower_respawn":
            if outages:
                outages[-1].end = e["clock_s"]
        else:
            back = e["clock_s"] + rule["inhibitor_down_s"] if kind == "inhibitor" and rule else None
            outages.append(Outage(start=e["clock_s"], end=back))
    out = []
    for name, kind, side, xy in rules.BUILDINGS:
        u, v = to_uv(*rules.TOWER_MARKERS.get(name, xy))
        if view:
            u, v = mirror_uv(u, v)
        out.append(Building(id=name, kind=kind, team="us" if side == us else "them", u=u, v=v, down=down.get(name, [])))
    return out


def _scuttles(events: list[ClipEvent], rule: dict | None) -> list[Countdown]:
    """When each river's scuttle crab is due back after a recorded kill."""
    if rule is None:
        return []
    again = rule["camps"]["again"]["scuttle"]
    return [Countdown(kind=e.detail, start=e.t, spawns=e.t + again) for e in events if e.kind == "scuttle" and e.detail]


def _countdowns(events: list[ClipEvent], rule: dict | None) -> list[Countdown]:
    if rule is None:
        return []
    herald = next((e.t for e in events if e.kind == "herald"), 1185)
    out = [
        Countdown(kind=kind, start=0, spawns=at, ends=herald if kind == "herald" else None)
        for kind, at in rule["first"].items()
    ]
    dragons = {"us": 0, "them": 0}
    for e in events:
        if e.kind not in rule["again"]:
            continue
        kind = e.kind
        if kind == "dragon" and e.team:
            dragons[e.team] += 1
            kind = "elder" if max(dragons.values()) >= 4 else "dragon"  # four drakes is a soul
        out.append(Countdown(kind=kind, start=e.t, spawns=e.t + rule["again"][kind]))
    return sorted(out, key=lambda c: c.start)
