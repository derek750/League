"""Read GRID event feeds: streaming, sessions, state merging and reversals."""

import io
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import zstandard


def read_envelopes(path: Path) -> Iterator[dict]:
    """Stream one series file line by line."""
    with open(path, "rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as stream:
        for line in io.TextIOWrapper(stream, encoding="utf-8"):
            if line.strip():
                yield json.loads(line)


def split_sessions(envelopes: Iterable[dict]) -> Iterator[tuple[int, dict]]:
    """Number the feed sessions from 1.

    A session starts at grid-started-feed or when sequenceNumber restarts. A few
    files have no grid-started-feed at all, so the first envelope always starts one.
    """
    session, previous = 0, None
    for env in envelopes:
        started = any(e["type"] == "grid-started-feed" for e in env["events"])
        if previous is None or started or env["sequenceNumber"] <= previous:
            session += 1
        previous = env["sequenceNumber"]
        yield session, env


def merge(base: dict, patch: dict) -> dict:
    """Merge a partial state into base, in place. Lists of objects merge by id.

    Something missing from the patch is unchanged, never deleted.
    """
    for key, new in patch.items():
        old = base.get(key)
        if isinstance(new, dict) and isinstance(old, dict):
            merge(old, new)
        elif isinstance(new, list) and isinstance(old, list) and _has_ids(new) and _has_ids(old):
            index = {item["id"]: item for item in old}
            for item in new:
                if item["id"] in index:
                    merge(index[item["id"]], item)
                else:
                    old.append(item)
        else:
            base[key] = new
    return base


def _has_ids(items: list) -> bool:
    return all(isinstance(i, dict) and "id" in i for i in items)


def is_reversal(event: dict) -> bool:
    return "-!" in event["type"]


@dataclass
class SeriesState:
    """The state of one feed session, kept current by applying events in order."""

    state: dict = field(default_factory=dict)
    rolled_back_games: set[str] = field(default_factory=set)

    def apply(self, event: dict) -> None:
        new = event.get("seriesState")
        if new is not None:  # feed start and end events claim a full state but carry none
            if event.get("includesFullState"):
                self.state = new
            else:
                merge(self.state, new)
        if is_reversal(event):
            self._reverse(event)

    def _reverse(self, event: dict) -> None:
        action = event["action"].lstrip("!")
        if action in ("picked", "banned"):
            for undone in (event.get("seriesStateDelta") or {}).get("games") or []:
                ids = {a["id"] for a in undone.get("draftActions") or []}
                game = self.game(undone["id"])
                if game and game.get("draftActions"):
                    game["draftActions"] = [a for a in game["draftActions"] if a["id"] not in ids]
        elif event["type"] == "series-!started-game":
            game_id = event["target"]["id"]
            self.rolled_back_games.add(game_id)
            self.state["games"] = [g for g in self.games() if g["id"] != game_id]
        elif event["type"] == "grid-!validated-series":
            self.state["valid"] = False

    def games(self) -> list[dict]:
        return self.state.get("games") or []

    def game(self, game_id: str) -> dict | None:
        return next((g for g in self.games() if g["id"] == game_id), None)


class ReversalMatcher:
    """Pairs each "!" event with the latest event it undoes."""

    def __init__(self) -> None:
        self._open = defaultdict(list)

    @staticmethod
    def _key(event: dict, game_id: str | None) -> tuple:
        return (event["type"].replace("-!", "-"), event["actor"]["id"], event["target"]["id"], game_id)

    def add(self, event: dict, game_id: str | None) -> str | None:
        """Record an event. For a reversal, return the id of the event it undoes."""
        key = self._key(event, game_id)
        if not is_reversal(event):
            self._open[key].append(event["id"])
            return None
        return self._open[key].pop() if self._open[key] else None


@dataclass(slots=True)
class GameEvent:
    """One event with the game it belongs to and that game's clock."""

    session: int
    seq: int
    occurred_at: str
    event: dict
    game_id: str | None
    game: dict | None  # the event's own partial or full view of that game
    clock: int | None


def game_events(envelopes: Iterable[dict]) -> Iterator[GameEvent]:
    for session, env in split_sessions(envelopes):
        for event in env["events"]:
            games = (event.get("seriesState") or {}).get("games") or []
            game = games[-1] if games else None
            yield GameEvent(
                session=session,
                seq=env["sequenceNumber"],
                occurred_at=env["occurredAt"],
                event=event,
                game_id=game["id"] if game else None,
                game=game,
                clock=((game or {}).get("clock") or {}).get("currentSeconds"),
            )


def player_positions(game: dict | None) -> dict[str, tuple[float, float]]:
    """Raw position of every player that has one in this view of the game."""
    found = {}
    for team in (game or {}).get("teams") or []:
        for player in team.get("players") or []:
            position = player.get("position")
            if position:
                found[player["id"]] = (position["x"], position["y"])
    return found


def assisters(event: dict) -> list[str]:
    """Players credited with an assist on this kill."""
    game = (event["actor"].get("stateDelta") or {}).get("game") or {}
    return [a["playerId"] for a in game.get("killAssistsReceivedFromPlayer") or []]
