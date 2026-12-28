/** Everything on the map at one moment, whether it comes from a clip or a scene. */
import type { Building, Clip, Mark, Role, Scene, Team, Ward } from "../api";
import { wavesAt, type Wave } from "../minions";
import { hudAt, isDown, noData, seenAt, timersAt, trailAt, type Seen, type Spot, type Timer, type TrailLine } from "../playback";
import { inGap, marksAt, positionAt, stretches } from "../scene";
import type { Layers } from "./layers";

export type Body = { id: string; team: Team; role: Role | null; champion: string; name: string; seen: Seen; trail: TrailLine[]; casting?: boolean };
export type Route = { team: Team; points: Spot[] };

export type Picture = {
  bodies: Body[];
  routes: Route[]; // whole paths of a scene's players
  buildings: { id: string; kind: Building["kind"]; team: Team; spot: Spot; down: boolean }[];
  timers: Timer[];
  waves: Wave[];
  wards: Ward[];
  marks: Mark[];
  grid: boolean;
  names: boolean;
  noData?: boolean;
};

const CAST_S = 3; // how long a ring marks an ultimate on the map

const routesOf = (scene: Scene): Route[] =>
  scene.players.filter((p) => !p.hidden).flatMap((p) => stretches(p.path).filter((part) => part.length > 1).map((points) => ({ team: p.team, points })));

export function clipPicture(clip: Clip, t: number, layers: Layers, hidden: Set<string>, compare: Scene | null): Picture {
  const seconds = t - clip.start;
  const hud = hudAt(clip.hud, t);
  const bodies = clip.players.flatMap((who, slot): Body[] => {
    if (hidden.has(String(slot))) return [];
    let seen = seenAt(clip.tracks[slot], seconds, clip.walk);
    if (!layers.lastSeen && seen.kind === "lost") seen = { kind: "lost", lastSeen: null };
    const cast = hud.players[slot].ult_at;
    return [{ ...who, casting: cast != null && t - cast < CAST_S, id: String(slot), seen, trail: layers.trails ? trailAt(clip.tracks[slot], seconds, 10, clip.walk) : [] }];
  });
  return {
    bodies,
    noData: noData(clip.tracks.map((track) => seenAt(track, seconds, clip.walk))),
    routes: layers.sketch && compare ? routesOf(compare) : [],
    buildings: layers.buildings ? clip.buildings.map((b) => ({ ...b, spot: { u: b.u, v: b.v }, down: isDown(b.down, t) })) : [],
    timers: layers.objectives ? timersAt(clip, t) : [],
    waves: layers.minions && clip.minions ? wavesAt(clip.minions, t) : [],
    wards: [],
    marks: [],
    grid: layers.grid,
    names: layers.names,
  };
}

export function scenePicture(scene: Scene, buildings: Building[], t: number, layers: Layers): Picture {
  return {
    bodies: scene.players
      .filter((p) => !p.hidden)
      .map((p) => ({ ...p, name: "", seen: { kind: "here", observed: !inGap(p.path, t), spot: positionAt(p.path, t) }, trail: [] })),
    routes: layers.trails ? routesOf(scene) : [],
    buildings: layers.buildings
      ? buildings.map((b) => ({ ...b, spot: { u: b.u, v: b.v }, down: scene.buildings_down.includes(b.id) }))
      : [],
    timers: [],
    waves: [],
    wards: layers.wards ? scene.wards : [],
    marks: layers.marks ? marksAt(scene, t) : [],
    grid: layers.grid,
    names: layers.names,
  };
}
