/** Everything on the map at one moment, whether it comes from a clip or a scene. */
import type { Building, Clip, Mark, Role, Scene, Team, Ward } from "../api";
import { wavesAt, type Wave } from "../minions";
import { hudAt, isDown, noData, seenAt, timersAt, trailAt, type Seen, type Spot, type Timer, type TrailLine } from "../playback";
import { campsAt, type CampState, type Cleared } from "../camps";
import { inGap, marksAt, positionAt, stretches } from "../scene";
import type { Layers } from "./layers";
import { CAMPS, mirrorSpot } from "./terrain";
import { SIGHT, type Source } from "./vision";
import { pitAt, type Pit } from "./objectives";
import { PIT_SPOTS } from "./appearance";

export type Body = { id: string; team: Team; role: Role | null; champion: string; name: string; seen: Seen; trail: TrailLine[]; casting?: boolean };
export type Route = { team: Team; points: Spot[] };

export type Picture = {
  bodies: Body[];
  routes: Route[];
  buildings: { id: string; kind: Building["kind"]; team: Team; spot: Spot; down: boolean }[];
  timers: Timer[];
  pits?: (Pit & { spot: Spot })[];
  waves: Wave[];
  wards: Ward[];
  marks: Mark[];
  grid: boolean;
  names: boolean;
  noData?: boolean;
  mirrored: boolean; // the terrain is reflected, as the players are
  camps: CampState[];
  vision: { team: Team; sources: Source[] } | null;
};

/** What a team sees with: champions on the map, standing towers and nexus, and wards. */
function eyes(team: Team, bodies: Body[], buildings: Picture["buildings"], wards: Ward[]): Source[] {
  return [
    ...bodies.flatMap((b) => (b.team === team && b.seen.kind === "here" ? [{ spot: b.seen.spot, radius: SIGHT.champion }] : [])),
    ...buildings.flatMap((b) => (b.team === team && !b.down && b.kind !== "inhibitor" ? [{ spot: b.spot, radius: SIGHT.tower }] : [])),
    ...wards.filter((w) => w.team === team).map((w) => ({ spot: { u: w.u, v: w.v }, radius: SIGHT.ward })),
  ];
}

const CAST_S = 3; // how long a ring marks an ultimate on the map

const routesOf = (scene: Scene, t: number): Route[] =>
  scene.players.filter((p) => !p.hidden).flatMap((p) => stretches(p.path, t).filter((part) => part.length > 1).map((points) => ({ team: p.team, points })));

function mapCamps(clip: Clip | null, t: number, layers: Layers, cleared: Cleared, mirrored = false): CampState[] {
  if (!layers.camps) return [];
  if (!clip) return CAMPS.map((c) => ({ ...c, left: null, yours: false }));
  return campsAt(clip, t, cleared).map((c) => ({
    ...c, spot: mirrored ? mirrorSpot(c.spot) : c.spot, left: layers.campTimers ? c.left : null,
  }));
}

export function clipPicture(
  clip: Clip, t: number, layers: Layers, hidden: Set<string>, compare: { scene: Scene; start: number } | null, vision: Team | null = null, cleared: Cleared = {},
): Picture {
  const seconds = t - clip.start;
  const hud = hudAt(clip.hud, t);
  const bodies = clip.players.flatMap((who, slot): Body[] => {
    if (hidden.has(String(slot))) return [];
    let seen = seenAt(clip.tracks[slot], seconds, clip.walk);
    if (!layers.lastSeen && seen.kind === "lost") seen = { kind: "lost", lastSeen: null };
    const cast = hud.players[slot].ult_at;
    return [{ ...who, casting: cast != null && t - cast < CAST_S, id: String(slot), seen, trail: layers.trails ? trailAt(clip.tracks[slot], seconds, 10, clip.walk) : [] }];
  });
  const mirrored = clip.view === 1;
  const towers = clip.buildings.map((b) => ({ ...b, spot: { u: b.u, v: b.v }, down: isDown(b.down, t) }));
  // A player hidden from the screen still sees for their team.
  const everyone = clip.players.map((who, slot): Body => ({ ...who, id: String(slot), seen: seenAt(clip.tracks[slot], seconds, clip.walk), trail: [] }));
  return {
    bodies,
    mirrored,
    camps: mapCamps(clip, t, layers, cleared, mirrored),
    vision: vision && { team: vision, sources: eyes(vision, everyone, towers, []) },
    noData: noData(clip.tracks.map((track) => seenAt(track, seconds, clip.walk))),
    routes: layers.sketch && compare ? routesOf(compare.scene, t - compare.start) : [],
    buildings: layers.buildings ? towers : [],
    timers: layers.objectives ? timersAt(clip, t) : [],
    pits: layers.objectives ? (["dragon", "baron"] as const).flatMap((name) => {
      const pit = pitAt(clip, name, t);
      return pit ? [{ ...pit, spot: mirrored ? mirrorSpot(PIT_SPOTS[name]) : PIT_SPOTS[name] }] : [];
    }) : [],
    waves: layers.minions && clip.minions ? wavesAt(clip.minions, t) : [],
    wards: [],
    marks: [],
    grid: layers.grid,
    names: layers.names,
  };
}

export function scenePicture(
  scene: Scene, buildings: Building[], t: number, layers: Layers, vision: Team | null = null,
  source: Clip | null = null, cleared: Cleared = {},
): Picture {
  const gameTime = (scene.origin?.start ?? 0) + t;
  const clip = source && scene.origin && gameTime <= source.end ? source : null;
  const bodies: Body[] = scene.players
    .filter((p) => !p.hidden)
    .map((p) => ({ ...p, name: "", seen: { kind: "here", observed: !inGap(p.path, t), spot: positionAt(p.path, t) }, trail: [] }));
  const towers = buildings.map((b) => ({ ...b, spot: { u: b.u, v: b.v }, down: scene.buildings_down.includes(b.id) }));
  return {
    bodies,
    mirrored: false,
    camps: mapCamps(clip, gameTime, layers, cleared),
    vision: vision && { team: vision, sources: eyes(vision, bodies, towers, scene.wards) },
    routes: layers.trails ? routesOf(scene, t) : [],
    buildings: layers.buildings ? towers : [],
    timers: layers.objectives && clip ? timersAt(clip, gameTime) : [],
    waves: [],
    wards: layers.wards ? scene.wards : [],
    marks: layers.marks ? marksAt(scene, t) : [],
    grid: layers.grid,
    names: layers.names,
  };
}
