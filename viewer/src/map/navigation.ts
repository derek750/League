import type { Clip } from "../api";
import { patchName } from "../economy";
import type { Spot } from "../playback";
import { mirrorSpot } from "./terrain";

export type BaronTerrain = "unknown" | "hunting" | "territorial" | "all-seeing";
type Side = Clip["us"]["side"];
export type Navigation = {
  u: number; v: number; cell: number; units: number;
  width: number; height: number; blocked: Uint8Array;
};
export type NavigationPack = Omit<Navigation, "blocked"> & { maps: Record<string, string> };
export type Route = { points: Spot[]; distance: number; adjustedStart: boolean; adjustedEnd: boolean };
const packs = new Map<string, Promise<NavigationPack>>();
const masks = new WeakMap<NavigationPack, Map<string, Navigation>>();

export const navigationSeason = (patch: string | null): string => {
  const season = patch && patchName(patch).split(".")[0];
  return season === "25" ? "15" : season === "26" || !season ? "16" : "";
};

export function loadNavigation(season: string): Promise<NavigationPack> {
  if (!season) return Promise.reject(new Error("Walking routes are unavailable for this map version."));
  let pending = packs.get(season);
  if (!pending) {
    pending = fetch("/art/navigation-" + season + ".json", { cache: "no-cache" }).then(async (r) => {
      if (!r.ok) throw new Error("Navigation grid missing. Run ghostline art --navigation-only, then reload.");
      return (await r.json()) as NavigationPack;
    }).catch((e) => {
      packs.delete(season);
      throw e;
    });
    packs.set(season, pending);
  }
  return pending;
}

export function navigationAt(pack: NavigationPack, clip: Clip, at: number, seconds = 0, baron: BaronTerrain = "unknown") {
  const dragons = clip.events.filter((event) => event.kind === "dragon" && event.t <= at);
  const element = dragons[2]?.detail?.toLowerCase();
  const variant = dragons.length < 2 || element === "cloud" || element === "hextech"
    ? "base" : element && Object.hasOwn(pack.maps, element) ? element : "unknown";
  const spawn = clip.countdowns.find((timer) => timer.kind === "baron" && timer.start === 0)?.spawns;
  const hasBaronTerrain = spawn != null && at + seconds >= spawn;
  const changing = spawn != null && at < spawn && hasBaronTerrain;
  const activeBaron = hasBaronTerrain ? baron : "hunting";
  const atakhan = !!pack.maps.atakhan && clip.countdowns.some((t) => t.kind === "atakhan" && t.spawns <= at + seconds);
  const key = [variant, activeBaron, changing, atakhan].join("/");
  let grids = masks.get(pack);
  if (!grids) {
    grids = new Map();
    masks.set(pack, grids);
  }
  let grid = grids.get(key);
  if (!grid) {
    const base = atob(pack.maps.base);
    const cup = atob(pack.maps.territorial || pack.maps.base);
    const tunnel = atob(pack.maps["all-seeing"] || pack.maps.base);
    const extra = atakhan ? atob(pack.maps.atakhan) : null;
    const blocked = Uint8Array.from(atob(pack.maps[variant]), (c, i) => {
      const ground = c.charCodeAt(0), original = base.charCodeAt(i);
      const territorial = cup.charCodeAt(i), allSeeing = tunnel.charCodeAt(i);
      const baronFlags = activeBaron === "unknown" ? original | territorial | allSeeing
        : activeBaron === "territorial" ? territorial : activeBaron === "all-seeing" ? allSeeing : original;
      const canOpen = !changing && activeBaron !== "unknown" && variant !== "unknown";
      const rift = baronFlags === original ? ground : canOpen ? baronFlags : ground | baronFlags;
      const added = extra ? extra.charCodeAt(i) & ~original : 0;
      return rift | added;
    });
    grid = { ...pack, blocked };
    grids.set(key, grid);
  }
  return { grid, uncertain: variant === "unknown", hasBaronTerrain };
}

type GridPoint = { x: number; y: number };
const distance = (a: GridPoint, b: GridPoint) => Math.hypot(a.x - b.x, a.y - b.y);
const diagonals = Math.SQRT2;
const steps = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, 1], [1, -1], [-1, -1]] as const;

class Frontier {
  private data: { id: number; f: number; cost: number }[] = [];

  push(item: { id: number; f: number; cost: number }) {
    const items = this.data;
    let i = items.length;
    while (i > 0) {
      const parent = (i - 1) >> 1;
      if (items[parent].f <= item.f) break;
      items[i] = items[parent];
      i = parent;
    }
    items[i] = item;
  }

  pop() {
    const items = this.data;
    const first = items[0];
    const last = items.pop();
    if (!first || !last || !items.length) return first;
    let i = 0;
    while (i * 2 + 1 < items.length) {
      let child = 2 * i + 1;
      if (child + 1 < items.length && items[child + 1].f < items[child].f) child++;
      if (items[child].f >= last.f) break;
      items[i] = items[child];
      i = child;
    }
    items[i] = last;
    return first;
  }
}

/** Walk the touched grid cells, including both cells at a diagonal corner. */
function clear(a: GridPoint, b: GridPoint, open: (x: number, y: number) => boolean) {
  let x = Math.floor(a.x), y = Math.floor(a.y);
  const endX = Math.floor(b.x), endY = Math.floor(b.y);
  const dx = b.x - a.x, dy = b.y - a.y;
  const sx = Math.sign(dx), sy = Math.sign(dy);
  const stepX = dx ? 1 / Math.abs(dx) : Infinity, stepY = dy ? 1 / Math.abs(dy) : Infinity;
  let crossX = dx ? (dx > 0 ? x + 1 - a.x : a.x - x) * stepX : Infinity;
  let crossY = dy ? (dy > 0 ? y + 1 - a.y : a.y - y) * stepY : Infinity;
  if (!open(x, y)) return false;
  while (x !== endX || y !== endY) {
    const nextX = x === endX ? Infinity : crossX;
    const nextY = y === endY ? Infinity : crossY;
    if (Math.abs(nextX - nextY) < 1e-9) {
      if (!open(x + sx, y) || !open(x, y + sy)) return false;
      x += sx; y += sy;
      crossX += stepX; crossY += stepY;
    } else if (nextX < nextY) {
      x += sx;
      crossX += stepX;
    } else {
      y += sy;
      crossY += stepY;
    }
    if (!open(x, y)) return false;
  }
  return true;
}

function snap(p: GridPoint, open: (x: number, y: number) => boolean, limit: number) {
  const col = Math.floor(p.x), row = Math.floor(p.y);
  if (open(col, row)) return p;
  let best = limit;
  let result: GridPoint | null = null;
  for (let y = row - Math.ceil(limit); y <= row + Math.ceil(limit); y++) {
    for (let x = col - Math.ceil(limit); x <= col + Math.ceil(limit); x++) {
      if (!open(x, y)) continue;
      const point = { x: x + 0.5, y: y + 0.5 };
      const d = distance(p, point);
      if (d < best) { best = d; result = point; }
    }
  }
  return result;
}

/** Minimum-cost A* on the walkable grid, with legal line-of-sight shortcuts. */
export function findRoute(grid: Navigation, from: Spot, to: Spot, side: Side, mirrored: boolean, range = 0, turret = false): Route | null {
  const { width, height, cell, units, u, v, blocked } = grid;
  const bit = side === "blue" ? 1 : 2;
  const open = (x: number, y: number) => x >= 0 && x < width && y >= 0 && y < height && !(blocked[y * width + x] & bit);
  const convert = (spot: Spot) => {
    const p = mirrored ? mirrorSpot(spot) : spot;
    return { x: (p.u - u) / cell, y: (p.v - v) / cell };
  };
  const original = convert(from), target = convert(to);
  const unit = cell * units;
  const radius = range / unit;
  const start = snap(original, open, 125 / unit);
  const end = radius ? target : snap(target, open, 125 / unit);
  if (!start || !end) return null;
  // Display markers can overlap the wall beside a turret. Measure attack
  // range to the turret, but check the approach against walkable ground.
  const attackEdge = turret && radius ? snap(target, open, 200 / unit) : null;
  if (turret && radius && !attackEdge) return null;
  const finish = (points: GridPoint[]): Route => ({
    points: points.map(({ x, y }) => {
      const p = { u: u + x * cell, v: v + y * cell };
      return mirrored ? mirrorSpot(p) : p;
    }),
    distance: points.reduce((sum, point, i) => i ? sum + distance(points[i - 1], point) * unit : 0, 0),
    adjustedStart: start !== original,
    adjustedEnd: end !== target,
  });
  const canAttack = (p: GridPoint) => {
    const d = distance(p, end);
    if (d > radius + 1e-9) return false;
    if (attackEdge) return clear(p, attackEdge, open);
    // A neutral monster's center can occupy a blocked cell. Check up to its footprint.
    const share = d <= 1 ? 0 : (d - 1) / d;
    return clear(p, { x: p.x + (end.x - p.x) * share, y: p.y + (end.y - p.y) * share }, open);
  };
  const direct = distance(start, end);
  const share = direct ? Math.max(0, 1 - radius / direct) : 0;
  const nearest = { x: start.x + (end.x - start.x) * share, y: start.y + (end.y - start.y) * share };
  if (clear(start, nearest, open) && (!radius || canAttack(nearest))) return finish(share ? [start, nearest] : [start]);

  const cellId = (p: GridPoint) => Math.floor(p.y) * width + Math.floor(p.x);
  const first = cellId(start), goal = cellId(end);
  const center = (id: number) => ({ x: id % width + 0.5, y: Math.floor(id / width) + 0.5 });
  const cost = new Float64Array(width * height).fill(Infinity);
  const parent = new Int32Array(cost.length).fill(-1);
  const front = new Frontier();
  const estimate = (p: GridPoint) => Math.max(0, distance(p, radius ? end : center(goal)) - radius);
  cost[first] = 0;
  front.push({ id: first, f: estimate(center(first)), cost: 0 });
  for (let node = front.pop(); node; node = front.pop()) {
    if (node.cost !== cost[node.id]) continue;
    const here = center(node.id);
    if (radius ? canAttack(here) : node.id === goal) {
      const chain: GridPoint[] = radius ? [] : [end];
      for (let id = node.id; id >= 0; id = parent[id]) chain.push(center(id));
      chain.push(start);
      chain.reverse();
      const waypoints = [start];
      for (let i = 0; i < chain.length - 1;) {
        let next = chain.length - 1;
        while (next > i + 1 && !clear(chain[i], chain[next], open)) next--;
        waypoints.push(chain[next]);
        i = next;
      }
      return finish(waypoints);
    }
    const x = Math.floor(here.x), y = Math.floor(here.y);
    for (const [dx, dy] of steps) {
      if (!open(x + dx, y + dy) || (dx && dy && (!open(x + dx, y) || !open(x, y + dy)))) continue;
      const id = node.id + dy * width + dx;
      const next = node.cost + (dx && dy ? diagonals : 1);
      if (next >= cost[id]) continue;
      cost[id] = next;
      parent[id] = node.id;
      front.push({ id, f: next + estimate(center(id)), cost: next });
    }
  }
  return null;
}
