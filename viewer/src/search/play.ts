/** What the coach has drawn, and what to look for in a result. The drawing is an ordinary scene. */
import type { Clip, Moment, ReadStep, Role, Scene, ScenePlayer, Team } from "../api";
import { seenAt, type Spot } from "../playback";
import { copyClip, emptyScene, followLine, otherSide, positionAt, ROLES } from "../scene";

export type Seat = { id: string; team: Team; role: Role; key: string };
export type Box = [x: number, y: number, width: number]; // a square of the map, which is 1000 wide

export const foe = (team: Team): Team => (team === "us" ? "them" : "us");
export const PERSON: Record<Role, string> = { top: "top laner", jungle: "jungler", mid: "mid laner", bot: "bot laner", support: "support" };
export const SEATS: Seat[] = (["us", "them"] as const).flatMap((team, i) =>
  ROLES.map((role, j) => ({ id: `${team}-${role}`, team, role, key: String((i * 5 + j + 1) % 10) })),
);
const DRAWING_ORDER: Role[] = ["jungle", "mid", "bot", "support", "top"];
export const SHORTEST_S = 6;
export const LONGEST_S = 30;
const SEARCHED_POINTS = 6; // more only makes a search slower
const NEAR = 0.14; // of the map's width: about a screen around the play
const FRESH_S = 5; // how old a last sighting may be and still count

export const px = ({ u, v }: Spot): [number, number] => [u * 1000, (1 - v) * 1000];
export const clamp = (x: number, low: number, high: number): number => Math.min(high, Math.max(low, x));
const apart = (a: Spot, b: Spot): number => Math.hypot(a.u - b.u, a.v - b.v);
const drawable = (seconds: number): number => clamp(Math.round(seconds), SHORTEST_S, LONGEST_S);

/** Give a player the route just drawn, or a place to stand. */
export function setRoute(scene: Scene, id: string, line: Spot[]): Scene {
  const seat = SEATS.find((s) => s.id === id);
  const old = scene.players.find((p) => p.id === id);
  if (!old && !seat) return scene;
  const player: ScenePlayer = { champion: "", hidden: false, ...(old ?? seat!), path: [{ t: 0, u: line[0].u, v: line[0].v, gap: false }] };
  const { id: name, team, role, champion, hidden, path } = player;
  const next = { ...scene, origin: null, players: [...scene.players.filter((p) => p.id !== id), { id: name, team, role, champion, hidden, path }] };
  const length = line.slice(1).reduce((sum, p, i) => sum + apart(p, line[i]), 0);
  return length > 0 ? followLine(next, id, line, clamp(Math.round(length / 0.025), 5, 28) + 1) : next;
}

/** Who to draw next: the first of our players without a place, going on from the one just drawn. */
export function nextSeat(scene: Scene, id: string): string | null {
  const seat = SEATS.find((s) => s.id === id);
  if (!seat) return null;
  const order = [...DRAWING_ORDER.slice(DRAWING_ORDER.indexOf(seat.role)), ...DRAWING_ORDER].map((role) => `${seat.team}-${role}`);
  return order.find((other) => !scene.players.some((p) => p.id === other)) ?? null;
}

/** The scene with fewer points a player, as it is sent to the search. */
export function forSearch(scene: Scene): Scene {
  const last = SEARCHED_POINTS - 1;
  const thin = (path: ScenePlayer["path"]) => {
    if (path.length <= SEARCHED_POINTS) return path;
    if (path.some((k) => k.gap)) return Array.from({ length: SEARCHED_POINTS }, (_, i) => path[Math.round((i / last) * (path.length - 1))]);
    const [from, to] = [path[0].t, path[path.length - 1].t];
    return Array.from({ length: SEARCHED_POINTS }, (_, i) => {
      const t = from + (i / last) * (to - from);
      return { t, ...spotOf(positionAt(path, t)), gap: false };
    });
  };
  return { ...scene, players: scene.players.map((p) => ({ ...p, path: thin(p.path) })) };
}

const spotOf = ({ u, v }: Spot): Spot => ({ u, v });

/** One step of a sentence as a drawing the coach can check, and change. */
export function sceneOf(step: ReadStep | undefined): Scene {
  if (!step) return emptyScene();
  const taken = new Set<string>();
  const players = step.players.map((p, i): ScenePlayer => {
    const seat = `${p.team}-${p.role}`;
    const id = p.role && !taken.has(seat) ? seat : `${p.team}-any-${i}`; // the coach didn't say who
    taken.add(id);
    return { id, team: p.team, role: p.role ?? null, champion: "", hidden: false, path: p.path.map((k) => ({ ...spotOf(k), t: k.t, gap: k.gap ?? false })) };
  });
  return { ...emptyScene(), name: step.says, seconds: step.seconds, players };
}

/** The slots a drawing is about. A player without a role could be anyone on that team. */
export function slotsOf(scene: Scene): Set<number> {
  const slots = new Set<number>();
  for (const p of scene.players) {
    const first = p.team === "us" ? 0 : 5;
    for (const [i, role] of ROLES.entries()) if (p.role === null || p.role === role) slots.add(first + i);
  }
  return slots;
}

/** The square of map a play happens in, for its card. */
export function crop(scene: Scene): Box {
  const spots = scene.players.flatMap((p) => p.path.map(px));
  if (!spots.length) return [0, 0, 1000];
  const [low, high] = [Math.min, Math.max].map((f) => [0, 1].map((j) => f(...spots.map((p) => p[j]))));
  const width = clamp(Math.max(high[0] - low[0], high[1] - low[1]) + 190, 430, 1000);
  const [x, y] = [0, 1].map((j) => clamp((low[j] + high[j]) / 2 - width / 2, 0, 1000 - width));
  return [x, y, width];
}

/** The drawing as it lies on a result's map, and the side that makes the play. */
export type Laid = { scene: Scene; side: Team };

/** The map of a result is never turned: blue is always bottom-left. When red made the play, the drawing is turned to match. */
export function lay(scene: Scene, view: Moment["view"]): Laid {
  const ours = scene.players.filter((p) => p.team === "us").length;
  const side = scene.players.length - ours > ours ? "them" : "us";
  return view === 1 ? { scene: otherSide(scene), side: foe(side) } : { scene, side };
}

/** The two teams of a result by their real sides: us is blue and them is red. */
export const clubs = (m: Moment): Record<Team, string> => (m.view === 1 ? { us: m.them, them: m.us } : { us: m.us, them: m.them });

/** The slots seen close to where the drawn play ends. There may be more: about half of positions are unknown. */
export function around(clip: Clip, { scene, side }: Laid, t: number): number[] {
  const ends = scene.players.filter((p) => p.team === side).map((p) => p.path[p.path.length - 1]);
  if (!ends.length) return [];
  const middle = { u: ends.reduce((sum, p) => sum + p.u, 0) / ends.length, v: ends.reduce((sum, p) => sum + p.v, 0) / ends.length };
  return clip.tracks.flatMap((track, slot) => {
    const seen = seenAt(track, t - clip.start, clip.walk);
    const at = seen.kind === "here" ? seen.spot : seen.kind === "lost" && seen.lastSeen && seen.lastSeen.ago <= FRESH_S ? seen.lastSeen : null;
    return at && apart(at, middle) < NEAR ? [slot] : [];
  });
}

/** The seconds of a result to look at: the whole match, or the one step of a sentence being checked. */
export function partOf(moment: Moment, step: number, seconds: number): { from: number; to: number } {
  const at = moment.step_starts?.[step];
  return at === undefined ? { from: moment.play_start, to: moment.play_end } : { from: at, to: Math.min(at + seconds, moment.end) };
}

/** Turn a moment into the drawing, to find more like it. Only the players that matter are kept. */
export function likeMoment(clip: Clip, from: number, to: number, slots: Set<number>): Scene {
  const length = drawable(to - from);
  const copy = copyClip(clip, from, Math.min(from + length, clip.end));
  const keep = new Set([...slots].map((slot) => `${slot < 5 ? "us" : "them"}-${ROLES[slot % 5]}`));
  const players = copy.players.map((p) => ({ ...p, id: `${p.team}-${p.role}`, champion: "" })).filter((p) => keep.has(p.id));
  return { ...copy, players, buildings_down: [] };
}
