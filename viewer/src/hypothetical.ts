import { movementSpeedAt } from "./economy";
import type { components } from "./api-types";
import type { Clip, Scene, ScenePlayer } from "./api";
import { findRoute, type Navigation } from "./map/navigation";
import { mirrorSpot, PITS } from "./map/terrain";
import { clock, hudAt, isDown, OBSERVED, type Spot } from "./playback";
import { asBlue, emptyScene } from "./scene";
import { attacks, fighterAt, innerRulesFor, innerTurret, monsterRulesFor, monsterAt, outerAt, rulesFor, type Attacker, type Health } from "./objectiveStats";

export type Instruction = components["schemas"]["Instruction"];
type Intent = components["schemas"]["ScenarioIntent"];
type Order = Instruction & { pin?: Spot };
export type Plan = { orders: Map<number, Order>; last: number[]; seconds: number };
export const newPlan = (): Plan => ({ orders: new Map(), last: [], seconds: 45 });
const normalize = (name: string) => name.toLowerCase().replace(/[^a-z0-9]/g, "");
const aliases: Record<string, string> = { adc: "bot", bottom: "bot", jg: "jungle", sup: "support", jgl: "jungle", middle: "mid" };

export function revise(clip: Clip, old: Plan, intent: Intent, pin: Spot | null): Plan {
  if (intent.lookup) throw new Error("Replay questions cannot edit the plan.");
  if (intent.question || (!intent.orders.length && intent.seconds == null)) {
    throw new Error(intent.question || "Which champions should move, and where?");
  }
  const plan = { orders: new Map(old.orders), last: old.last, seconds: intent.seconds ?? old.seconds };
  for (const step of intent.orders) {
    const slots = new Set<number>();
    if (!step.actors.length) old.last.forEach((i) => slots.add(i));
    for (const actor of step.actors) {
      const key = normalize(actor);
      if (key === "all" && step.side === "unspecified") throw new Error("Which side should move together?");
      const role = aliases[key] ?? key;
      const candidates = clip.players.flatMap((p, i) => {
        if (step.side === "previous" && !old.last.some((j) => clip.players[j].team === p.team)) return [];
        if (["us", "them"].includes(step.side) && step.side !== p.team) return [];
        if (["red", "blue"].includes(step.side) && step.side !== clip[p.team].side) return [];
        return role === p.role || key === normalize(p.champion) || key === "all" ? [i] : [];
      });
      if (!candidates.length || (key !== "all" && candidates.length !== 1)) {
        throw new Error("Choose a side and role for " + actor + ", for example Red mid.");
      }
      candidates.forEach((i) => slots.add(i));
    }
    if (!slots.size) throw new Error("Who should do that?");
    for (const slot of slots) {
      const before = old.orders.get(slot);
      const edit = step.target === "previous";
      if (edit && !before) throw new Error("Where should " + clip.players[slot].champion + " go?");
      const delay = step.delay ?? ((edit ? before?.delay ?? 0 : 0) + (step.shift ?? 0));
      if (delay < 0 || delay > 90) throw new Error("That departure falls outside the scenario. Try an absolute delay.");
      if (step.target === "pin" && !pin) throw new Error("Click the map to set a destination first.");
      plan.orders.set(slot, {
        ...(edit && before ? before : step), delay, shift: null, hp: step.hp ?? (edit ? before?.hp ?? null : null),
        pin: edit ? before?.pin : pin ?? undefined,
      });
    }
    plan.last = [...slots];
  }
  return plan;
}

// Branches only see observations up to the cursor. Replay interpolation can
// depend on a future sighting, so use a bounded, labelled last sighting instead.
const MAX_START_AGE = 5;

function lastLive(track: Clip["tracks"][number], frame: number) {
  for (let i = frame; i >= Math.max(0, frame - MAX_START_AGE); i--) {
    if (track.alive[i] === false) break;
    const u = track.u[i], v = track.v[i];
    if (track.source[i] === OBSERVED && track.alive[i] && u != null && v != null) {
      return { u, v, age: frame - i };
    }
    if (track.respawns.includes(i)) break;
  }
  return null;
}

export function freeze(clip: Clip, at: number, starts: ReadonlyMap<number, Spot> = new Map()) {
  const frame = at - clip.start;
  if (!Number.isInteger(frame) || frame < 0 || at > clip.end) throw new Error("Choose a recorded second.");
  const assumptions = new Map<number, string>();
  const players = clip.players.flatMap((who, slot): ScenePlayer[] => {
    const start = starts.get(slot);
    const live = lastLive(clip.tracks[slot], frame);
    const position = start ?? live;
    if (!position) return [];
    const { u, v } = position;
    if (start) assumptions.set(slot, "manual start, assumed alive");
    else if (live?.age) assumptions.set(slot, "last seen " + live.age + "s earlier");
    return [{ id: String(slot), team: who.team, role: who.role, champion: who.champion, hidden: false, path: [{ t: 0, u, v, gap: false }] }];
  });
  return {
    ...emptyScene(), assumptions, players, seconds: 45, name: "Hypothetical",
    buildings_down: clip.buildings.filter((b) => isDown(b.down, at)).map((b) => asBlue(b.id, clip.view)),
    origin: { game_id: clip.game.id, start: at, view: clip.view },
  };
}

type Target = Spot & { name: string; stats?: Health; hp?: number; note?: string; id?: string; minor?: number; spawn?: number };
const lanes = { top: { u: 0.13, v: 0.87 }, mid: { u: 0.5, v: 0.5 }, bot: { u: 0.85, v: 0.15 } };
const facing = (clip: Clip, spot: Spot) => clip.view === 1 ? mirrorSpot(spot) : spot;

function targetAt(clip: Clip, at: number, slot: number, step: Order): Target | null {
  const team = clip.players[slot].team;
  const kind = step.target;
  const rules = rulesFor(clip.game.patch);
  if (kind === "hold") return null;
  if (kind === "pin" && step.pin) return { ...step.pin, name: "map pin" };
  if (kind === "base") return { name: "base", ...(team === "us" ? { u: 0.06, v: 0.06 } : { u: 0.94, v: 0.94 }) };
  if (kind === "lane" && step.lane) return { name: step.lane + " lane", ...facing(clip, lanes[step.lane]) };
  if (kind === "outer" || kind === "inner") {
    const side = clip[team].side === "blue" ? "red" : "blue";
    const tower = clip.buildings.find((b) => b.id === side + "-tower-" + step.lane + "-" + kind);
    if (!tower || isDown(tower.down, at)) throw new Error(side + " " + step.lane + " " + kind + " turret is unavailable here.");
    const name = side + " " + step.lane + " " + kind;
    const spot = { name, id: tower.id, u: tower.u, v: tower.v };
    const turretRules = kind === "inner" ? innerRulesFor(clip.game.patch) : rules;
    if (!turretRules) return spot;
    // Match a reported plate to its nearest turret. The feed lacks chip damage between breaks.
    const lost = clip.events.filter((e) => {
      if (e.kind !== "plate" || e.t > at || e.u == null || e.v == null) return false;
      const { u, v } = e;
      const distance = Math.hypot(u - tower.u, v - tower.v);
      return distance < 0.06 && !clip.buildings.some((b) =>
        b.id.includes("-tower-") && b.id !== tower.id && !isDown(b.down, e.t) &&
        Math.hypot(u - b.u, v - b.v) < distance);
    }).length;
    const stats = kind === "inner" ? innerTurret() : outerAt(at, turretRules.minor === 0, 5000 - lost * 1000);
    if (lost >= 5 && stats.thresholds.length) throw new Error("All five plates have been taken.");
    return { ...spot, stats, minor: turretRules.minor, hp: lost && stats.thresholds.length ? stats.thresholds[lost - 1] : stats.max, note: !stats.thresholds.length ? "Plates expired at 14:00 · full HP assumed" : lost + " located breaks · HP estimated at segment start" };
  }
  if (kind !== "herald" && kind !== "dragon" && kind !== "baron") throw new Error("Choose a destination.");
  const name = { herald: "Herald", dragon: "Dragon", baron: "Baron" }[kind];
  const pit = facing(clip, kind === "dragon" ? PITS.dragon : PITS.baron);
  const taken = clip.events.filter((e) => e.t <= at && e.kind === kind);
  if (kind === "dragon" && clip.countdowns.some((c) => c.kind === "elder" && c.start <= at)) throw new Error("The map has moved to Elder. Choose a pin for movement.");
  if (kind === "herald" && taken.length) throw new Error("Herald was already taken at this moment.");
  const timer = clip.countdowns.filter((c) => c.kind === kind && c.start <= at).at(-1);
  if (!timer || (taken.length && timer.spawns <= taken.at(-1)!.t) || (kind === "herald" && at >= 1185)) {
    throw new Error(name + " is outside its spawn window. Use a map pin to move there.");
  }
  const objective = { name, ...pit, spawn: timer.spawns };
  const monsterRules = monsterRulesFor(clip.game.patch);
  if (!monsterRules) return objective;
  // The level at a future spawn is an estimate from the frozen state.
  const levels = hudAt(clip.hud, Math.min(at, Math.max(timer.spawns, clip.start))).players.map((p) => p.level);
  const average = levels.reduce((sum, level) => sum + level, 0) / levels.length;
  const stats = monsterAt(kind, average);
  const levelAt = timer.spawns > at || timer.spawns < clip.start ? " at the fork" : " at spawn";
  return { ...objective, stats, minor: monsterRules.minor, hp: stats.max, note: "Estimated level " + stats.level + levelAt + " · full HP assumed" };
}

export function project(clip: Clip, at: number, plan: Plan, grid: Navigation | null, starts?: ReadonlyMap<number, Spot>) {
  const { assumptions, ...snapshot } = freeze(clip, at, starts);
  const groups = new Map<string, { target: Target; attackers: Attacker[]; missing: boolean; team: string; override: number | null }>();
  const warnings = new Set<string>();
  const contested = new Set<string>();
  const lines: string[] = [];
  const unrouted: number[] = [];
  const players = snapshot.players.map((player) => {
    const slot = Number(player.id);
    const order = plan.orders.get(slot);
    const assumption = assumptions.get(slot);
    if (!order) {
      if (assumption) warnings.add(player.champion + " · " + assumption + ". Assumed to hold.");
      return player;
    }
    if (assumption) warnings.add(player.champion + " · " + assumption + ". Route and timing are estimates.");
    const target = targetAt(clip, at, slot, order);
    if (!target) {
      lines.push(player.champion + " · hold");
      return player;
    }
    if (!target.stats && (target.id || ["herald", "dragon", "baron"].includes(order.target))) warnings.add(target.name + " stats unavailable for this version. Movement only.");
    const name = player.champion || player.role || player.id;
    const stats = fighterAt(clip, slot, at);
    const delay = order.delay ?? 0;
    const side = clip[player.team].side;
    const reach = target.id || target.spawn != null ? Math.min(700, clip.players[slot].base?.attackrange ?? 125) : 0;
    const knownSpeed = stats?.moveSpeed ?? movementSpeedAt(clip, slot, at);
    const speed = knownSpeed ?? 350;
    if (!stats && target.stats) warnings.add(name + " lacks combat stats. Damage is unknown.");
    const route = grid && findRoute(grid, player.path[0], target, side, clip.view === 1, reach, target.id != null);
    if (!grid || !route) {
      unrouted.push(slot);
      lines.push(name + " → " + target.name + " · " + (grid ? "no walkable route from this start" : "waiting for navigation data"));
      return player;
    }
    if (route.adjustedStart) warnings.add(name + " starts at nearby walkable ground.");
    if (route.adjustedEnd) warnings.add(target.name + " is on blocked terrain. The route ends on nearby walkable ground.");
    const path = [{ ...route.points[0], t: 0, gap: false }];
    const arrive = delay + route.distance / speed;
    const attackAt = Math.max(arrive, (target.spawn ?? at) - at);
    if (delay > 0) path.push({ ...path[0], t: Math.min(delay, plan.seconds) });
    let time = delay;
    for (let i = 1; i < route.points.length && time < plan.seconds; i++) {
      const from = route.points[i - 1], to = route.points[i];
      const travel = Math.hypot(to.u - from.u, to.v - from.v) * grid.units / speed;
      if (!travel) continue;
      const share = Math.min(1, (plan.seconds - time) / travel);
      time += share * travel;
      path.push({ t: Math.min(time, plan.seconds), u: from.u + (to.u - from.u) * share, v: from.v + (to.v - from.v) * share, gap: false });
    }
    lines.push(name + " → " + target.name + " · " + Math.round(route.distance).toLocaleString() +
      " units · " + (knownSpeed == null ? "assumed " : "") + Math.round(speed) + " MS · ETA +" + arrive.toFixed(1) + "s" + (attackAt > arrive ? " · waits for " + clock(target.spawn!) : ""));
    if (target.stats) {
      const group = groups.get(target.name) ?? { target, attackers: [], missing: false, team: side, override: null };
      if (group.team !== side) contested.add(target.name);
      if (order.hp != null) {
        if (group.override != null && group.override !== order.hp) throw new Error("Give the same starting HP to everyone attacking " + target.name + ".");
        group.override = order.hp;
      }
      if (stats) group.attackers.push({ name, arrive: attackAt, stats });
      else group.missing = true;
      groups.set(target.name, group);
    }
    return { ...player, path };
  });
  const unplaced = [...plan.orders.keys()].filter((slot) => !players.some((p) => p.id === String(slot)));
  // An absent attacker could change the payout or contest an objective.
  if (unplaced.length || unrouted.length) groups.clear();
  if (clip.stats_patch && clip.game.patch && clip.stats_patch.split(".").slice(0, 2).join(".") !== clip.game.patch.split(".").slice(0, 2).join(".")) {
    warnings.add("Champion estimates use a different data patch. See stats version below.");
  }
  for (const name of contested) {
    warnings.add(name + " is contested. Both sides move there. The fight and rewards are unresolved.");
    groups.delete(name);
  }
  const reports = [...groups.values()].map(({ target, attackers, team, override, missing }) => {
    const health = target.stats!;
    const hp = override ?? target.hp!;
    if (target.id && hp > target.hp!) throw new Error("Starting HP would restore a recorded plate. Choose " + target.hp + " HP or less.");
    if (hp > health.max) throw new Error(target.name + " has only " + health.max + " maximum HP.");
    if (health.tower && !health.inner && target.minor === 0) Object.assign(health, outerAt(at, true, hp));
    const duration = target.name === "Herald" ? Math.min(plan.seconds, 1185 - at) : plan.seconds;
    if (duration < plan.seconds) warnings.add("Herald damage stops at the assumed 19:45 despawn.");
    const result = attacks(health, missing ? [] : attackers, at, duration, hp, target.minor!);
    return { ...result, id: target.id, missing, name: target.name, health, team, note: override ? "Coach starting HP" : target.note };
  });
  const scene: Scene = { ...snapshot, players, seconds: plan.seconds };
  return { scene, lines, reports, unplaced, unrouted, warnings: [...warnings] };
}
