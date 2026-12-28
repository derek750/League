/** What a clip shows at one moment. Positions nobody recorded are never made up. */
import type { Clip, HudState, Track } from "./api";

export type Spot = { u: number; v: number };
export const OBSERVED = 1;

export type Seen =
  | { kind: "here"; spot: Spot; observed: boolean }
  | { kind: "dead" }
  | { kind: "lost"; lastSeen: (Spot & { ago: number }) | null };

const LAST_SEEN_S = 60;

const spotAt = (track: Track, i: number): Spot => ({ u: track.u[i]!, v: track.v[i]! });

/** Where one player is, a number of seconds into the clip. */
export function seenAt(track: Track, seconds: number): Seen {
  const i = Math.min(Math.max(Math.floor(seconds), 0), track.u.length - 1);
  if (track.source[i] !== 0) {
    if (!track.alive[i]) return { kind: "dead" };
    const spot = spotAt(track, i);
    const observed = track.source[i] === OBSERVED;
    if (!track.joins[i]) return { kind: "here", spot, observed };
    const next = spotAt(track, i + 1);
    const share = seconds - i;
    return { kind: "here", observed, spot: { u: spot.u + share * (next.u - spot.u), v: spot.v + share * (next.v - spot.v) } };
  }
  for (let j = i - 1; j >= Math.max(0, i - LAST_SEEN_S); j--) {
    if (track.source[j] !== 0) {
      if (track.alive[j]) return { kind: "lost", lastSeen: { ...spotAt(track, j), ago: i - j } };
      return track.respawns.some((at) => j < at && at <= i) ? { kind: "lost", lastSeen: null } : { kind: "dead" };
    }
  }
  return { kind: "lost", lastSeen: null };
}

export type TrailLine = { from: Spot; to: Spot; observed: boolean };

/** The lines walked in the last few seconds. Gaps, deaths and recalls stay empty. */
export function trailAt(track: Track, seconds: number, length = 10): TrailLine[] {
  const last = Math.min(Math.floor(seconds), track.u.length - 1);
  const lines: TrailLine[] = [];
  for (let i = Math.max(0, last - length); i < last; i++) {
    if (track.joins[i]) {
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

/** Objectives still to come, soonest first. One that is up or already taken has no timer. */
export function timersAt(clip: Clip, t: number): Timer[] {
  return clip.countdowns
    .filter((c) => c.start <= t && t < c.spawns)
    .map((c) => ({ kind: c.kind, left: Math.ceil(c.spawns - t) }))
    .sort((a, b) => a.left - b.left);
}

export const isDown = (down: { start: number; end: number | null }[], t: number): boolean =>
  down.some((o) => o.start <= t && (o.end === null || t < o.end));

export const clock = (seconds: number): string => {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
