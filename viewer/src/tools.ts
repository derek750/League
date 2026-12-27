/** What each editing tool does to a scene as the pointer moves. */
import type { Building, Scene, Team } from "./api";
import type { Gesture } from "./map/MapView";
import type { Spot } from "./playback";
import { addMark, addWard, erase, followLine, marksAt, placePlayer, positionAt, toggleBuilding } from "./scene";

export const TOOLS = {
  move: { key: "m", name: "Move", help: "Drag a player. Later in the scene, they walk there. Click a building to knock it down" },
  path: { key: "p", name: "Path", help: "Drag from a player to draw the route they take" },
  ink: { key: "d", name: "Draw", help: "Draw freely. Drawings are not searched" },
  arrow: { key: "a", name: "Arrow", help: "Drag to draw an arrow" },
  circle: { key: "c", name: "Circle", help: "Drag outwards from the middle" },
  text: { key: "t", name: "Text", help: "Click where the text goes" },
  ward: { key: "w", name: "Ward", help: "Click to place a ward. Hold Shift for a control ward" },
  erase: { key: "e", name: "Erase", help: "Click a drawing or a ward" },
  pan: { key: "h", name: "Pan", help: "Drag the map. The middle mouse button always does this, and scrolling zooms" },
} as const;

export type Tool = keyof typeof TOOLS;

/** One press of the pointer, from down to up. */
export type Stroke = { player: string | null; line: Spot[]; before: Scene };

const far = (a: Spot, b: Spot) => Math.hypot(a.u - b.u, a.v - b.v);

export function playerAt(scene: Scene, t: number, spot: Spot, reach: number): string | null {
  const near = scene.players
    .filter((p) => !p.hidden)
    .map((p) => ({ id: p.id, away: far(positionAt(p.path, t), spot) }))
    .filter((p) => p.away <= reach)
    .sort((a, b) => a.away - b.away);
  return near[0]?.id ?? null;
}

function toLine(spot: Spot, a: Spot, b: Spot): number {
  const length = far(a, b) ** 2;
  const share = length ? Math.min(1, Math.max(0, ((spot.u - a.u) * (b.u - a.u) + (spot.v - a.v) * (b.v - a.v)) / length)) : 0;
  return far(spot, { u: a.u + share * (b.u - a.u), v: a.v + share * (b.v - a.v) });
}

/** Which kinds of thing are switched on, because only what is visible can be rubbed out. */
type Shown = { marks: boolean; wards: boolean };

/** The drawing or ward under the pointer, newest first. */
export function drawnAt(scene: Scene, t: number, spot: Spot, reach: number, shown: Shown): string | null {
  const ward = shown.wards && [...scene.wards].reverse().find((w) => far(w, spot) <= reach);
  if (ward) return ward.id;
  if (!shown.marks) return null;
  const mark = [...marksAt(scene, t)].reverse().find((m) => {
    const points = m.points.map(([u, v]) => ({ u, v }));
    if (m.kind === "circle") return Math.abs(far(points[0], spot) - far(points[0], points[points.length - 1])) <= reach;
    if (m.kind === "text") return far(points[0], spot) <= 2 * reach;
    return points.some((p, i) => toLine(spot, points[Math.max(0, i - 1)], p) <= reach);
  });
  return mark?.id ?? null;
}

/** stay is how many seconds a drawing lasts, or null for the rest of the scene. */
type Options = { t: number; buildings: Building[]; team: Team; control: boolean; stay: number | null; shown: Shown };

export const DRAWS: Tool[] = ["ink", "arrow", "circle", "text"];
export const endOf = (t: number, stay: number | null): number | null => (stay === null ? null : t + stay);

/** The scene after this part of a stroke. The same scene means nothing changed. */
export function use(tool: Tool, stroke: Stroke, g: Gesture, { t, buildings, team, control, stay, shown }: Options): Scene {
  const scene = stroke.before;
  const [from, to] = [stroke.line[0], g.spot];
  switch (tool) {
    case "move": {
      if (stroke.player) return stroke.line.length > 1 ? placePlayer(scene, stroke.player, t, to) : scene;
      if (!g.end) return scene;
      const hit = buildings.find((b) => far(b, to) <= g.reach);
      return hit ? toggleBuilding(scene, hit.id) : scene;
    }
    case "path":
      return stroke.player ? followLine(scene, stroke.player, stroke.line) : scene;
    case "ink":
      return stroke.line.length > 1 ? addMark(scene, { kind: "ink", points: stroke.line.map((p) => [p.u, p.v]), text: "", start: t, end: endOf(t, stay) }) : scene;
    case "arrow":
    case "circle":
      return far(from, to) > g.reach / 2 ? addMark(scene, { kind: tool, points: [[from.u, from.v], [to.u, to.v]], text: "", start: t, end: endOf(t, stay) }) : scene;
    case "ward":
      return g.end ? addWard(scene, team, control ? "control" : "sight", to) : scene;
    case "erase": {
      const hit = g.start ? drawnAt(scene, t, to, g.reach, shown) : null;
      return hit ? erase(scene, hit) : scene;
    }
    default:
      return scene;
  }
}
