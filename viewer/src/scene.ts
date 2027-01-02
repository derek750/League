/** Scenes the coach builds. Every change returns a new scene, so undo is just the old one. */
import type { Clip, Keyframe, Mark, Role, SavedScene, Scene, ScenePlayer, Team } from "./api";
import { mirrorSpot } from "./map/terrain";
import { isDown, clock, type Spot } from "./playback";

export const ROLES: Role[] = ["top", "jungle", "mid", "bot", "support"];
export const LONGEST_S = 90;
const SAME_MOMENT_S = 0.25;
const COPY_EVERY_S = 5;
const LINE_POINTS = 5;

/** Where a new player appears: roughly in lane. */
const START: Record<Team, Record<Role, Spot>> = {
  us: { top: { u: 0.1, v: 0.76 }, jungle: { u: 0.26, v: 0.52 }, mid: { u: 0.45, v: 0.46 }, bot: { u: 0.76, v: 0.09 }, support: { u: 0.8, v: 0.11 } },
  them: { top: { u: 0.2, v: 0.91 }, jungle: { u: 0.74, v: 0.48 }, mid: { u: 0.54, v: 0.55 }, bot: { u: 0.91, v: 0.24 }, support: { u: 0.89, v: 0.2 } },
};

export const newId = (): string => crypto.randomUUID();

export const emptyScene = (): Scene => ({
  name: "Untitled scene",
  seconds: 15,
  clock: null,
  contains: [],
  players: [],
  wards: [],
  marks: [],
  buildings_down: [],
  notes: "",
  origin: null,
});

/** The editable part of a scene that came back from the server. */
export function fromSaved({ id: _id, saved_at: _savedAt, ...saved }: SavedScene): Scene {
  return { ...emptyScene(), ...saved } as Scene;
}

const clampSpot = ({ u, v }: Spot): Spot => ({ u: Math.min(1, Math.max(0, u)), v: Math.min(1, Math.max(0, v)) });

/** Whether this moment falls where nobody saw them, so the position is only the nearest known one. */
export const inGap = (path: Keyframe[], t: number): boolean => path.find((k) => k.t > t)?.gap ?? false;

/** Only show the route already travelled. Never join sightings across a gap. */
export function stretches(path: Keyframe[], t: number): Keyframe[][] {
  const parts: Keyframe[][] = [];
  for (const [i, k] of path.entries()) {
    if (k.t > t) {
      // End between samples at the same interpolated spot as the champion.
      if (i > 0 && !k.gap && path[i - 1].t < t) {
        parts[parts.length - 1].push({ ...positionAt(path, t), t, gap: false });
      }
      break;
    }
    if (k.gap || !parts.length) parts.push([k]);
    else parts[parts.length - 1].push(k);
  }
  return parts;
}

export function positionAt(path: Pick<Keyframe, "t" | "u" | "v" | "gap">[], t: number): Spot {
  const after = path.findIndex((k) => k.t >= t);
  if (after === -1) return path[path.length - 1];
  if (after === 0) return path[0];
  const [a, b] = [path[after - 1], path[after]];
  if (b.gap && t < b.t) return a; // they wait here, because nobody saw the way
  const share = (t - a.t) / (b.t - a.t);
  return { u: a.u + share * (b.u - a.u), v: a.v + share * (b.v - a.v) };
}

const changePlayer = (scene: Scene, id: string, change: (p: ScenePlayer) => ScenePlayer): Scene => ({
  ...scene,
  players: scene.players.map((p) => (p.id === id ? change(p) : p)),
});

export function addPlayer(scene: Scene, team: Team, role: Role): Scene {
  if (scene.players.some((p) => p.team === team && p.role === role)) return scene;
  const player: ScenePlayer = { id: newId(), team, role, champion: "", hidden: false, path: [{ t: 0, ...START[team][role], gap: false }] };
  return { ...scene, players: [...scene.players, player] };
}

export const removePlayer = (scene: Scene, id: string): Scene => ({ ...scene, players: scene.players.filter((p) => p.id !== id) });

export const setChampion = (scene: Scene, id: string, champion: string): Scene => changePlayer(scene, id, (p) => ({ ...p, champion }));

/** Give a player another role. Whoever had it takes theirs. */
export function setRole(scene: Scene, id: string, role: Role): Scene {
  const chosen = scene.players.find((p) => p.id === id)!;
  if (chosen.role === role) return scene;
  const occupant = scene.players.find((p) => p.team === chosen.team && p.role === role);
  return {
    ...scene,
    players: scene.players.map((p) =>
      p.id === id ? { ...p, role } : p === occupant ? { ...p, role: chosen.role } : p,
    ),
  };
}

export const setHidden = (scene: Scene, ids: string[], hidden: boolean): Scene => ({
  ...scene,
  players: scene.players.map((p) => (ids.includes(p.id) ? { ...p, hidden } : p)),
});

/** Put a player somewhere at a moment. Moving them later in the scene makes them walk there. */
export function placePlayer(scene: Scene, id: string, t: number, spot: Spot): Scene {
  return changePlayer(scene, id, (p) => {
    const rest = p.path.filter((k) => Math.abs(k.t - t) > SAME_MOMENT_S);
    return { ...p, path: [...rest, { t, ...clampSpot(spot), gap: false }].sort((a, b) => a.t - b.t) };
  });
}

/** Hold at the first known spot. A late sighting still starts late. */
export function holdPositions(scene: Scene): Scene {
  return { ...scene, players: scene.players.map((p) => ({ ...p, path: p.path.slice(0, 1) })) };
}

/** Make a player follow a drawn line over the whole scene, at a steady speed. */
export function followLine(scene: Scene, id: string, line: Spot[], points = LINE_POINTS): Scene {
  const steps = line.slice(1).map((p, i) => Math.hypot(p.u - line[i].u, p.v - line[i].v));
  const total = steps.reduce((a, b) => a + b, 0);
  if (total === 0) return scene;
  let walked = 0;
  const timed: Keyframe[] = line.map((p, i) => ({ t: (walked += i ? steps[i - 1] : 0) / total, ...p, gap: false }));
  const path = Array.from({ length: points }, (_, i) => {
    const share = i / (points - 1);
    return { t: share * scene.seconds, ...clampSpot(positionAt(timed, share)), gap: false };
  });
  return changePlayer(scene, id, (p) => ({ ...p, path }));
}

/** Stretch or squeeze the scene. Everyone keeps the same route. */
export function setSeconds(scene: Scene, seconds: number): Scene {
  const length = Math.min(LONGEST_S, Math.max(1, seconds));
  const scale = length / scene.seconds;
  return {
    ...scene,
    seconds: length,
    players: scene.players.map((p) => ({ ...p, path: p.path.map((k) => ({ ...k, t: Math.min(length, k.t * scale) })) })),
    marks: scene.marks.map((m) => ({ ...m, start: m.start * scale, end: m.end === null ? null : m.end * scale })),
  };
}

export const addMark = (scene: Scene, mark: Omit<Mark, "id">): Scene => ({ ...scene, marks: [...scene.marks, { ...mark, id: newId() }] });

export const addWard = (scene: Scene, team: Team, kind: "sight" | "control", spot: Spot): Scene => ({
  ...scene,
  wards: [...scene.wards, { id: newId(), team, kind, ...clampSpot(spot) }],
});

/** Remove a mark or a ward. Players and buildings can't be rubbed out by accident. */
export const erase = (scene: Scene, id: string): Scene => ({
  ...scene,
  marks: scene.marks.filter((m) => m.id !== id),
  wards: scene.wards.filter((w) => w.id !== id),
});

export const toggleBuilding = (scene: Scene, id: string): Scene => ({
  ...scene,
  buildings_down: scene.buildings_down.includes(id) ? scene.buildings_down.filter((b) => b !== id) : [...scene.buildings_down, id],
});

export const marksAt = (scene: Scene, t: number): Mark[] => scene.marks.filter((m) => m.kind === "ink" && m.start <= t && (m.end === null || t <= m.end));

/** In a scene we are always blue. A clip where we were red has its building names swapped. */
const asBlue = (id: string, view: Clip["view"]): string =>
  view === 0 ? id : id.startsWith("red-") ? id.replace("red-", "blue-") : id.replace("blue-", "red-");

/** A scene as the other side would play it: teams swapped and reflected across the river, as the search does. */
export const otherSide = (scene: Scene): Scene => ({
  ...scene,
  players: scene.players.map((p) => ({ ...p, team: p.team === "us" ? "them" : "us", path: p.path.map((k) => ({ ...k, ...mirrorSpot(k) })) })),
});

/** An editable copy of a real moment. Players nobody saw during it are left out. */
export function copyClip(clip: Clip, from: number, to: number): Scene {
  const seconds = Math.min(LONGEST_S, Math.max(1, Math.floor(to) - Math.floor(from)));
  const start = Math.floor(from) - clip.start;
  const players = clip.players.flatMap((who, slot): ScenePlayer[] => {
    const track = clip.tracks[slot];
    const path: Keyframe[] = [];
    let walking = false; // whether the last second leads into this one
    let next = 0;
    for (let t = 0; t <= seconds; t++) {
      const i = start + t;
      const joins = track.joins[i] && t < seconds;
      if (track.alive[i]) {
        // Both ends of every stretch are kept, and a few points along it.
        if (!walking || !joins || t >= next) {
          path.push({ t, u: track.u[i]!, v: track.v[i]!, gap: !walking && t > 0 });
          next = t + COPY_EVERY_S;
        }
      }
      walking = joins;
    }
    if (!path.length) return [];
    return [{ id: newId(), team: who.team, role: who.role, champion: who.champion, hidden: false, path }];
  });
  return {
    ...emptyScene(),
    name: `${clip.us.name} v ${clip.them.name}, ${clock(from)}`,
    seconds,
    players,
    buildings_down: clip.buildings.filter((b) => isDown(b.down, from)).map((b) => asBlue(b.id, clip.view)),
    origin: { game_id: clip.game.id, start: Math.floor(from), view: clip.view },
  };
}
