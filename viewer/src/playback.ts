/** What a clip shows at one moment. A guessed position is only ever a short walk, and always marked. */
import type { Clip, HudState, Track } from "./api";

export type Spot = { u: number; v: number };
export const OBSERVED = 1;

export type Seen =
  | { kind: "here"; spot: Spot; observed: boolean }
  | { kind: "dead" }
  | { kind: "lost"; lastSeen: (Spot & { ago: number }) | null };

const LAST_SEEN_S = 60;

const spotAt = (track: Track, i: number): Spot => ({ u: track.u[i]!, v: track.v[i]! });

type Walk = Clip["walk"];

const between = (a: Spot, b: Spot, share: number): Spot => ({ u: a.u + share * (b.u - a.u), v: a.v + share * (b.v - a.v) });

/** The recorded seconds either side of a short gap that a player could simply have walked across. */
function gapAround(track: Track, i: number, walk: Walk): [number, number] | null {
  let a = i;
  while (a >= 0 && i - a < walk.gap_s && track.source[a] === 0) a--;
  let b = i + 1;
  while (b < track.u.length && b - a <= walk.gap_s && track.source[b] === 0) b++;
  if (a < 0 || b >= track.u.length || b - a < 2 || b - a > walk.gap_s) return null;
  if (!track.alive[a] || !track.alive[b] || track.respawns.some((at) => a < at && at <= b)) return null;
  const [from, to] = [spotAt(track, a), spotAt(track, b)];
  return Math.hypot(to.u - from.u, to.v - from.v) <= walk.speed * (b - a) + walk.slack ? [a, b] : null;
}

/** Where one player is, a number of seconds into the clip. */
export function seenAt(track: Track, seconds: number, walk?: Walk): Seen {
  const i = Math.min(Math.max(Math.floor(seconds), 0), track.u.length - 1);
  const gap = walk && gapAround(track, i, walk);
  if (gap) {
    const [a, b] = gap;
    const share = Math.max(0, seconds - a) / (b - a);
    return { kind: "here", observed: share === 0 && track.source[a] === OBSERVED, spot: between(spotAt(track, a), spotAt(track, b), share) };
  }
  if (track.source[i] !== 0) {
    if (!track.alive[i]) return { kind: "dead" };
    const spot = spotAt(track, i);
    const observed = track.source[i] === OBSERVED;
    if (!track.joins[i]) return { kind: "here", spot, observed };
    return { kind: "here", observed, spot: between(spot, spotAt(track, i + 1), seconds - i) };
  }
  for (let j = i - 1; j >= Math.max(0, i - LAST_SEEN_S); j--) {
    if (track.source[j] !== 0) {
      if (track.alive[j]) return { kind: "lost", lastSeen: { ...spotAt(track, j), ago: i - j } };
      return track.respawns.some((at) => j < at && at <= i) ? { kind: "lost", lastSeen: null } : { kind: "dead" };
    }
  }
  return { kind: "lost", lastSeen: null };
}

/** A gap in the recording, as opposed to everyone being dead. */
export const noData = (players: Seen[]): boolean => players.some((p) => p.kind === "lost") && !players.some((p) => p.kind === "here");

/** Recording gaps in game seconds. The first second with data is outside the gap. */
export function recordingGaps(clip: Pick<Clip, "start" | "end" | "tracks" | "walk">) {
  const gaps: { start: number; end: number }[] = [];
  let start: number | null = null;
  for (let t = clip.start; t < clip.end; t++) {
    const missing = noData(clip.tracks.map((track) => seenAt(track, t - clip.start, clip.walk)));
    if (missing && start === null) start = t;
    if (!missing && start !== null) {
      gaps.push({ start, end: t });
      start = null;
    }
  }
  if (start !== null) gaps.push({ start, end: clip.end });
  return gaps;
}

/** Clip stripes to the visible window while retaining the duration of each original cut. */
export function timelineGaps(clip: Parameters<typeof recordingGaps>[0], from: number, to: number) {
  const gaps = recordingGaps(clip);
  if (to > clip.end) gaps.push({ start: clip.end, end: to });
  return gaps.filter((g) => g.end > from && g.start < to).map(({ start, end }) => ({
    left: Math.max(start, from), right: Math.min(end, to), duration: end - start,
  }));
}

export type TrailLine = { from: Spot; to: Spot; observed: boolean };

/** The lines walked in the last few seconds. Gaps, deaths and recalls stay empty. */
export function trailAt(track: Track, seconds: number, length = 10, walk?: Walk): TrailLine[] {
  const last = Math.min(Math.floor(seconds), track.u.length - 1);
  const lines: TrailLine[] = [];
  for (let i = Math.max(0, last - length); i < last; i++) {
    const gap = walk && gapAround(track, i, walk);
    if (gap) {
      const [a, b] = gap;
      const at = (second: number) => between(spotAt(track, a), spotAt(track, b), (second - a) / (b - a));
      lines.push({ from: at(i), to: at(i + 1), observed: false });
    } else if (track.joins[i]) {
      const observed = track.source[i] === OBSERVED && track.source[i + 1] === OBSERVED;
      lines.push({ from: spotAt(track, i), to: spotAt(track, i + 1), observed });
    }
  }
  return lines;
}

/** The last entry that has started. Entries are in time order and the first always counts. */
export function hudAt(hud: HudState[], t: number): HudState {
  let low = 0;
  let high = hud.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (hud[middle].t <= t) low = middle;
    else high = middle - 1;
  }
  return hud[low];
}

export type Timer = { kind: string; left: number };

export const TIMER_NAME: Record<string, string> = { dragon: "Dragon", elder: "Elder", baron: "Baron", herald: "Herald", grub: "Grubs", atakhan: "Atakhan" };

const timerSlot = (kind: string) => kind === "elder" ? "dragon" : kind;

function currentCountdowns(clip: Clip, t: number) {
  const latest = new Map<string, Clip["countdowns"][number]>();
  for (const countdown of clip.countdowns) {
    if (countdown.start > t) continue;
    const key = timerSlot(countdown.kind);
    const previous = latest.get(key);
    if (!previous || previous.start <= countdown.start) latest.set(key, countdown);
  }
  return [...latest.values()];
}

/** Objectives still to come, soonest first. */
export function timersAt(clip: Clip, t: number): Timer[] {
  return currentCountdowns(clip, t)
    .filter((c) => t < c.spawns)
    .map((c) => ({ kind: c.kind, left: Math.ceil(c.spawns - t) }))
    .sort((a, b) => a.left - b.left);
}

export type PitMarker = { pit: "dragon" | "baron"; kind: string; left: number | null };

/** One marker per pit. A live objective takes precedence over the next spawn. */
export function pitsAt(clip: Clip, t: number): PitMarker[] {
  const current = currentCountdowns(clip, t);
  const marks: PitMarker[] = [];
  for (const pit of ["dragon", "baron"] as const) {
    const kinds = pit === "dragon" ? ["dragon", "elder"] : ["baron", "herald", "grub"];
    const candidates = current.filter((c) => kinds.includes(c.kind));
    const active = candidates.find((c) => c.kind !== "grub" && c.spawns <= t && t < (c.ends ?? Infinity));
    if (active) {
      marks.push({ pit, kind: active.kind, left: null });
    } else {
      const next = candidates.filter((c) => t < c.spawns && (c.ends == null || c.spawns < c.ends))
        .sort((a, b) => a.spawns - b.spawns)[0];
      if (next) marks.push({ pit, kind: next.kind, left: Math.ceil(next.spawns - t) });
    }
  }
  return marks;
}

export const isDown = (down: { start: number; end: number | null }[], t: number): boolean =>
  down.some((o) => o.start <= t && (o.end === null || t < o.end));

const LEAD_S = 5;

/** Where to jump for the next event (1) or the one before (-1): a few seconds early, to see it coming. */
export function jumpTo(times: number[], t: number, direction: 1 | -1): number | null {
  const stops = times.map((at) => at - LEAD_S);
  // Going back allows a second, or a running clock could never get past the stop it just left.
  return (direction > 0 ? stops.find((s) => s > t + 0.5) : stops.filter((s) => s < t - 0.9).pop()) ?? null;
}

/** Seconds until an ultimate is back, at most: haste and resets aren't recorded, and both only shorten it. */
export function ultLeft(cooldowns: number[], level: number, usedAt: number | null | undefined, now: number): number {
  if (usedAt == null || !cooldowns.length) return 0;
  const rank = level >= 16 ? 2 : level >= 11 ? 1 : 0;
  return Math.max(0, Math.ceil(cooldowns[Math.min(rank, cooldowns.length - 1)] - (now - usedAt)));
}

export const clock = (seconds: number): string => {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
