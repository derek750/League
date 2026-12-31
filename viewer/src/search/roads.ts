/** Where a player has been, second by second, ready to draw. */
import type { Clip, ScenePlayer } from "../api";
import { mirrorSpot } from "../map/terrain";
import { seenAt, trailAt, type Spot } from "../playback";
import { px } from "./play";

export const enum Link { None, Seen, Guess }
/** links[i] says how spots[i] leads to spots[i + 1]: not at all, as recorded, or filled in between two recorded places. */
export type Road = { spots: (Spot | null)[]; links: Link[] };

const kept = new WeakMap<Clip, [Road[], Road[]]>();

/** One road for each slot. Turned roads show the map as the real sides saw it. */
export function roadsOf(clip: Clip, turned = false): Road[] {
  let both = kept.get(clip);
  if (!both) {
    const roads = clip.tracks.map((track): Road => ({
      spots: track.u.map((_, i) => {
        const seen = seenAt(track, i, clip.walk);
        return seen.kind === "here" ? seen.spot : null;
      }),
      links: track.u.slice(1).map((_, i) => {
        const line = trailAt(track, i + 1, 1, clip.walk)[0];
        return line ? (line.observed ? Link.Seen : Link.Guess) : Link.None;
      }),
    }));
    both = [roads, roads.map((r) => ({ ...r, spots: r.spots.map((p) => p && mirrorSpot(p)) }))];
    kept.set(clip, both);
  }
  return both[turned ? 1 : 0];
}

/** A drawn route. Its steps are points, not seconds. */
export const drawnRoad = (path: ScenePlayer["path"]): Road => ({ spots: path, links: path.slice(1).map((k) => (k.gap ? Link.None : Link.Seen)) });

export function along({ spots, links }: Road, at: number): Spot | null {
  const i = Math.min(Math.floor(at), spots.length - 1);
  const from = spots[i];
  const share = at - i;
  if (!from || share <= 0) return from ?? null;
  const to = links[i] ? spots[i + 1] : null;
  return to ? { u: from.u + share * (to.u - from.u), v: from.v + share * (to.v - from.v) } : null;
}

/** The part of a road between two steps as an SVG path. A guess is one dash a second, and unseen stretches are left out. */
export function pen(road: Road, from: number, to: number): string {
  const put = (letter: string, at: number) => {
    const [x, y] = px(along(road, at)!);
    return `${letter}${x.toFixed(1)} ${y.toFixed(1)}`;
  };
  let d = "";
  let down = false;
  for (let i = Math.max(0, Math.floor(from)); i < Math.min(to, road.links.length); i++) {
    if (road.links[i] === Link.Seen) {
      d += (down ? "" : put("M", Math.max(from, i))) + put("L", Math.min(to, i + 1));
      down = true;
      continue;
    }
    down = false;
    if (road.links[i] === Link.None) continue;
    const [a, b] = [Math.max(from, i + 0.22), Math.min(to, i + 0.62)];
    if (b > a) d += put("M", a) + put("L", b);
  }
  return d;
}
