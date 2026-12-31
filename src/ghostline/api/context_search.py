"""Compare causal starting frames locally, after story search has checked the play."""

from dataclasses import dataclass

import numpy as np
import polars as pl

from ghostline import config, gamestate
from ghostline.api import rules
from ghostline.api.library import Library, empty_map
from ghostline.api.schemas import StartingFact
from ghostline.geometry import mirror_uv
from ghostline.roles import ROLES
from ghostline.sketch import slot
from ghostline.story import Story
from ghostline.windows import OBSERVED


@dataclass
class Frame:
    positions: np.ndarray
    age: np.ndarray
    living: np.ndarray
    gold: float | None
    status: np.ndarray
    timers: np.ndarray
    towers: dict[str, tuple[float, float, bool]]
    second: int
    patch: str | None


class ContextRanker:
    def __init__(self, library: Library, stories, story: Story, pin=None):
        self.library, self.stories = library, stories
        self.settings = config.load()["search_from_here"]
        self.roles = set()
        self.objectives = set()
        self.focus = []
        for step in story.steps:
            for drawing in step.drawings:
                for player in drawing.players:
                    if player.path:
                        self.focus.append((player.path[0].u, player.path[0].v))
                    if player.role:
                        self.roles.add((0 if player.who == "us" else 5) + ROLES.index(player.role))
            for crowd in step.crowd:
                if crowd.near:
                    self.focus.append((crowd.near.u, crowd.near.v))
                if crowd.role:
                    self.roles.add((0 if crowd.who == "us" else 5) + ROLES.index(crowd.role))
            self.focus.extend((t.near.u, t.near.v) for t in step.taken if t.near)
            self.objectives.update(t.kind for t in step.taken if t.kind in gamestate.MONSTERS)
            self.objectives.update(t.monster for t in step.timers)
        self.pin = pin if pin is not None else np.mean(self.focus, axis=0) if self.focus else None
        self._events = {}
        self._gold = {}
        self._buildings = empty_map()

    def frame(self, game: str, second: int, view: int) -> Frame:
        """Only observations at or before this second; interpolation can use future sightings."""
        first = self.library.offset(game)
        row = first + second
        states, timeline = self.stories.states, self.library.timeline
        slots = [slot(view, *divmod(i, 5)) for i in range(10)]
        positions, age = np.full((10, 2), np.nan), np.full(10, np.inf)
        maximum = self.settings["position_age_s"]
        for i, j in enumerate(slots):
            for ago in range(min(maximum, second) + 1):
                at = row - ago
                if self.stories.alive[at, j] != self.stories.alive[row, j]:
                    break  # a sighting before a death/respawn cannot locate this player
                if timeline.state[at, j] == OBSERVED and self.stories.alive[row, j]:
                    positions[i] = mirror_uv(*timeline.uv[at, j]) if view else timeline.uv[at, j]
                    age[i] = ago
                    break
        if game not in self._events:
            self._events[game] = self.library.events.filter(pl.col("game_id") == game, pl.col("kind").is_in(["tower", "tower_respawn"])).sort("clock_s", "seq").to_dicts()
        down = set()
        for event in self._events[game]:
            if event["clock_s"] > second:
                break
            name = rules.building_at("tower", event["x"], event["y"]) if event.get("x") is not None else event["target_id"]
            if event["kind"] == "tower":
                down.add(name)
            else:
                down.discard(name)
        towers = {}
        for b in self._buildings:
            if b.kind != "tower":
                continue
            side, name = b.id.split("-", 1)
            who = "us" if (side == "red") == bool(view) else "them"
            u, v = mirror_uv(b.u, b.v) if view else (b.u, b.v)
            towers[f"{who}-{name}"] = (u, v, b.id in down)
        gold = states.gold[row]
        lead = None if gold == gamestate.NO_GOLD else float(gold)
        if lead is None and getattr(self.library, "gold", None) is not None:
            if game not in self._gold:
                players = self.library.players.filter(pl.col("game_id") == game).select("player_id", "side")
                self._gold[game] = self.library.gold.filter(pl.col("game_id") == game).join(players, on="player_id").sort("clock_s")
            recent = self._gold[game].filter(pl.col("clock_s") <= second).group_by("player_id", "side").agg(pl.col("clock_s").last(), pl.col("earned").last())
            if recent.height == 10 and recent["clock_s"].min() >= second - config.load()["gold"]["max_age_s"]:
                lead = float(recent.filter(pl.col("side") == "blue")["earned"].sum() - recent.filter(pl.col("side") == "red")["earned"].sum())
        return Frame(
            positions, age, states.alive[row, [view, 1 - view]],
            None if lead is None else lead * (-1 if view else 1),
            states.status[row], states.timer[row], towers, second, self.library.summary(game).patch,
        )

    def compare(self, source: Frame, candidate: Frame) -> tuple[float, float, list[StartingFact], list[str]] | None:
        c = self.settings
        known = np.isfinite(source.age) & np.isfinite(candidate.age)
        important = sorted(self.roles) or list(range(10))
        if known.sum() < c["minimum_roles"] or known[important].sum() < (len(important) + 1) // 2:
            return None
        weights = np.ones(10)
        weights[important] = 3
        if self.pin is not None:
            distances = np.linalg.norm(source.positions - self.pin, axis=1)
            weights *= 1 + np.nan_to_num(1 / (1 + distances / c["position_scale"]), nan=0)
        freshness = np.maximum(0, 1 - np.maximum(source.age, candidate.age) / (c["position_age_s"] + 1))
        covered = float(np.sum(weights * known * freshness) / weights.sum())
        distances = np.linalg.norm(source.positions[known] - candidate.positions[known], axis=1)
        fit = float(np.average(1 / (1 + distances / c["position_scale"]), weights=weights[known] * freshness[known]))
        facts = [StartingFact(feature="positions", fit=fit, coverage=covered,
            detail=f"{known.sum()}/10 roles comparable; sightings up to {int(max(source.age[known].max(), candidate.age[known].max()))}s old")]
        scores = [(fit * covered, 5)]  # unknown roles cannot inflate the starting fit

        def add(feature, value, coverage, detail, weight):
            facts.append(StartingFact(feature=feature, fit=value, coverage=coverage, detail=detail))
            scores.append(((value or 0) * coverage, weight))

        alive_known = (source.living >= 0) & (candidate.living >= 0)
        alive_fit = float(np.mean(1 - np.abs(source.living[alive_known] - candidate.living[alive_known]) / 5)) if alive_known.any() else None
        add("living players", alive_fit, float(alive_known.mean()), f"Living players (us, them): source {source.living.tolist()}, match {candidate.living.tolist()}", 2)
        gold_fit = None if source.gold is None or candidate.gold is None else 1 / (1 + abs(source.gold - candidate.gold) / c["gold_scale"])
        add("gold lead", gold_fit, float(gold_fit is not None), f"Earned gold lead: source {source.gold if source.gold is not None else 'unknown'}, match {candidate.gold if candidate.gold is not None else 'unknown'}", 1)
        add("game clock", 1 / (1 + abs(source.second - candidate.second) / c["time_scale_s"]), 1, f"Match starts {candidate.second - source.second:+d}s later in game", 1)
        for name in sorted(self.objectives):
            i = gamestate.MONSTERS.index(name)
            a, b = int(source.status[i]), int(candidate.status[i])
            timer_known = source.timers[i] >= 0 and candidate.timers[i] >= 0
            value = None if min(a, b) < 0 else (0 if a != b else 1 / (1 + abs(int(source.timers[i]) - int(candidate.timers[i])) / 30) if timer_known else 0.5)
            add(name, value, float(value is not None), f"{name.title()}: source {gamestate.STATUS[a] if a >= 0 else 'unknown'} ({str(source.timers[i]) + 's to spawn' if source.timers[i] >= 0 else 'timer unknown'}); match {gamestate.STATUS[b] if b >= 0 else 'unknown'} ({str(candidate.timers[i]) + 's to spawn' if candidate.timers[i] >= 0 else 'timer unknown'})", 3)
        local = self.pin
        if local is None:
            local = np.mean(source.positions[[i for i in important if known[i]]], axis=0)
        nearby = sorted(source.towers, key=lambda name: np.linalg.norm(np.array(source.towers[name][:2]) - local))[:4]
        tower_fit = sum(source.towers[name][2] == candidate.towers[name][2] for name in nearby) / len(nearby)
        changed = [name for name in nearby if source.towers[name][2] != candidate.towers[name][2]]
        add("nearby turrets", tower_fit, 1, "Different standing turrets: " + ", ".join(changed) if changed else "Nearby turrets have the same recorded standing state", 3)
        observed = sorted((f for f in facts if f.fit is not None), key=lambda f: f.fit)
        differences = [f.detail for f in observed[:2]]
        differences.extend(f.detail for f in facts if f.fit is None)
        source_patch, match_patch = rules.patch_number(source.patch), rules.patch_number(candidate.patch)
        source_rules, match_rules = rules.for_patch(source.patch), rules.for_patch(candidate.patch)
        same_patch = source_patch is not None and source_patch == match_patch
        rule_fit = None if source_patch is None or match_patch is None else 1.0 if same_patch else 0.8 if source_rules == match_rules else 0.3
        rule_detail = "Same patch rules" if same_patch else f"Patch {source.patch or 'unknown'} → {candidate.patch or 'unknown'}"
        if not same_patch:
            changes = []
            if source_rules and match_rules:
                for name in sorted(self.objectives):
                    before, after = source_rules["first"].get(name), match_rules["first"].get(name)
                    if before != after:
                        changes.append(f"{name} first spawn {before}s → {after}s")
            if source_patch and match_patch and source_patch[0] != match_patch[0]:
                changes.append("plate rewards and availability use different seasonal rules; compare recorded counts and team income")
            rule_detail += ": " + ("; ".join(changes) or "check each replay's patch rules for reward and balance differences")
            differences.insert(0, rule_detail)
        add("patch rules", rule_fit, float(rule_fit is not None), rule_detail, 1)
        coverage = float(np.average([f.coverage for f in facts], weights=[w for _, w in scores]))
        return float(np.average([s for s, _ in scores], weights=[w for _, w in scores])), coverage, facts, differences
