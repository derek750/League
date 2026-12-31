import type { Clip, Scene, ScenePlayer } from "./api";
import { mirrorSpot } from "./map/terrain";
import { isDown, type Spot } from "./playback";
import { emptyScene } from "./scene";

export type Order = "stay" | "rotate";
export const assumptions = {
  seconds: 60, speed: 370, next: 600, siege: 100, after: 50, wave: 35, herald: 24,
};
export type Assumptions = typeof assumptions;
export type Actor = "bot" | "support" | "top" | "jungle";
type Start = Spot & { role: Actor; champion: string };
type Fork = { players: Start[]; tower: Spot; pit: Spot; down: string[] };
const PIT = { u: 0.332, v: 0.703 };
const blue = (role: Actor) => role === "bot" || role === "support";

export const supported = (clip: Clip) => /^(16|26)\.1(\.|$)/.test(clip.game.patch ?? "");

/** Use the observed frame only. Interpolation and clip copies can read ahead. */
export function forkAt(clip: Clip, time: number, sandbox: boolean, preset = false): Fork | string {
  if (time < clip.start || time > clip.end) return "Choose a time inside the replay.";
  if (time < 900 || time >= 1080) return "Start between 15:00 and 17:59 for this Herald preview.";
  if (!sandbox && !supported(clip)) {
    return "Plate rules need 26.1. Enable hypothetical rules to try this on another patch.";
  }
  if (!preset && clip.events.some((e) => e.kind === "herald" && e.t <= time)) return "Herald was already taken. Rewind to before the take.";
  const tower = clip.buildings.find((b) => b.id === "red-tower-bot-outer");
  if (!tower || (!preset && isDown(tower.down, time))) return "Red bot outer is unavailable at this time.";
  const pit = clip.view === 1 ? mirrorSpot(PIT) : PIT;
  const players: Start[] = [];
  const missing: string[] = [];
  for (const role of ["bot", "support", "top", "jungle"] as const) {
    const side = blue(role) ? "blue" : "red";
    const team = clip.us.side === side ? "us" : "them";
    const slot = clip.players.findIndex((p) => p.team === team && p.role === role);
    if (preset) {
      const origin = {
        bot: { u: 0.89, v: 0.18 }, support: { u: 0.85, v: 0.2 },
        top: { u: 0.19, v: 0.8 }, jungle: { u: 0.45, v: 0.62 },
      }[role];
      players.push({ role, champion: clip.players[slot]?.champion ?? "", ...(clip.view === 1 ? mirrorSpot(origin) : origin) });
      continue;
    }
    const track = clip.tracks[slot];
    const i = time - clip.start;
    const u = track?.u[i], v = track?.v[i];
    if (!track?.alive[i] || track.source[i] !== 1 || u == null || v == null) {
      missing.push(side + " " + role);
      continue;
    }
    players.push({ role, champion: clip.players[slot].champion, u, v });
  }
  if (missing.length) return "Choose a different time or use preset starts. Missing live positions for " + missing.join(", ") + ".";
  return { players, tower, pit, down: clip.buildings.filter((b) => !(preset && b.id === tower.id) && isDown(b.down, time)).map((b) => b.id) };
}

// 26.1 outer turrets have 9000 HP. This preview starts partway through plate one.
// https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/
export function siege(seconds: number, a: Assumptions) {
  let remaining = Math.max(0, Math.min(seconds, a.wave));
  let damage = 0;
  const breaks: number[] = [];
  for (const hp of [a.next, 1350, 1800, 2250, 2700]) {
    const rate = breaks.length ? a.after : a.siege;
    damage += Math.min(hp, remaining * rate);
    if (remaining < hp / rate) break;
    remaining -= hp / rate;
    breaks.push(Math.min(seconds, a.wave) - remaining);
  }
  return { damage: Math.round(damage), breaks };
}

export function simulate(fork: Fork, action: Order, a: Assumptions) {
  const arrivals = {} as Record<Actor, number>;
  const players = fork.players.map((who, index): ScenePlayer => {
    const { u, v, role, champion } = who;
    const target = blue(role) && action === "stay" ? fork.tower : fork.pit;
    const distance = Math.hypot(target.u - u, target.v - v);
    // Sketch straight-line travel to the edge of the objective. No wall or dash model.
    const travel = Math.max(0, distance * 15350 - 350) / a.speed;
    arrivals[role] = travel;
    const t = Math.min(travel, a.seconds);
    const fraction = distance ? t * a.speed / (distance * 15350) : 0;
    const path = [{ t: 0, u, v, gap: false }];
    if (t > 0) path.push({ t, u: u + fraction * (target.u - u), v: v + fraction * (target.v - v), gap: false });
    return { id: String(index), role, champion, team: blue(role) ? "us" : "them", hidden: false, path };
  });
  const scene: Scene = { ...emptyScene(), players, seconds: a.seconds, buildings_down: fork.down };
  const hit = Math.max(arrivals.bot, arrivals.support);
  const secure = Math.max(arrivals.top, arrivals.jungle) + a.herald;
  const contact = action === "rotate" ? Math.min(arrivals.bot, arrivals.support) : Infinity;
  const contest = contact <= secure ? contact : Infinity;
  const end = Math.min(a.seconds, contest);
  const objective = secure <= end && secure < contest;
  const tower = siege(action === "stay" ? end - hit : 0, a);
  return {
    scene, arrivals, end, hit, secure, objective, contested: contest <= a.seconds,
    damage: tower.damage, plates: tower.breaks.map((t) => t + hit),
    blueGold: tower.breaks.length * 80, redGold: objective ? 100 : 0,
  };
}
