/** Players and their paths, as SVG. Sizes are for a map 1000 wide, times k for a closer look. */
import { useRef } from "react";
import type { Clip, Role, Scene, Team } from "../api";
import { portrait } from "../map/art";
import { hudAt, seenAt, type Spot } from "../playback";
import { useArt } from "./art";
import { foe, px, turn } from "./play";
import { along, drawnRoad, pen, roadsOf, type Road } from "./roads";
import { HUE } from "./scenery";

const GLOW: Record<Team, string> = { us: "#a5ecff", them: "#ffb3b0" };
const DIM: Record<Team, string> = { us: "#2b7f9c", them: "#a5444a" };
const FILL: Record<Team, [string, string]> = { us: ["#0b3f59", "#0a1c28"], them: ["#5c171c", "#260f12"] };
const LAYERS = 9;
const BEAD_S = 5;
const KILL_S = 1.4; // how long a ring marks a kill

type TrailProps = { road: Road; from: number; to: number; life: number; team: Team; width: number; low?: number; beads?: boolean };

/** Where a player has been: bright and thick where they are now, fading out over `life` steps. Laid down in layers, so there are no seams. */
export function Trail({ road, from, to, life, team, width, low = 0, beads = false }: TrailProps) {
  const dark = [];
  const lit = [];
  let was = 0;
  for (let n = 1; n <= LAYERS; n++) {
    const d = pen(road, Math.min(to, Math.max(from, to - life * (1 - (n - 1) / LAYERS))), to);
    const goal = low + (1 - low) * (n / LAYERS) ** 1.25;
    const opacity = 1 - (1 - goal) / (1 - was);
    was = goal;
    if (!d) continue;
    if (n % 3 === 1) dark.push(<path key={n} d={d} strokeWidth={width * (1.1 + (0.9 * n) / LAYERS)} />);
    lit.push(<path key={n} d={d} strokeOpacity={opacity} strokeWidth={width * (0.45 + (0.55 * n) / LAYERS)} stroke={n > LAYERS - 3 ? GLOW[team] : HUE[team]} />);
  }
  const dots = [];
  if (beads) {
    for (let s = Math.floor((to - 0.6) / BEAD_S) * BEAD_S; s > to - life && s >= from; s -= BEAD_S) {
      const spot = road.spots[s];
      if (!spot) continue;
      const [x, y] = px(spot);
      dots.push(<circle key={s} cx={x} cy={y} r={width * 0.85} fill="#010a13" stroke={GLOW[team]} strokeWidth={width * 0.42} opacity={1 - (to - s) / life} />);
    }
  }
  return (
    <>
      <g fill="none" strokeLinejoin="round" strokeLinecap="round"><g stroke="#010a13" strokeOpacity=".35">{dark}</g>{lit}</g>
      {dots}
    </>
  );
}

type DotProps = { spot: Spot; team: Team; role: Role | null; r: number; lit?: boolean; champion?: string; dashed?: boolean; opacity?: number };

/** A player: their role icon, or their champion, in a ring of the team's colour. A dashed ring is where they were last seen. */
export function Dot({ spot, team, role, r, lit = true, champion, dashed = false, opacity }: DotProps) {
  const { icons } = useArt();
  const [x, y] = px(spot);
  const face = champion && icons;
  const [size, wide] = [r * 1.38, r * 1.14];
  return (
    <g opacity={opacity}>
      <circle cx={x} cy={y} r={wide} fill="#010a13" />
      <circle cx={x} cy={y} r={r} fill={FILL[team][lit ? 0 : 1]} stroke={(lit || face ? HUE : DIM)[team]} strokeWidth={r * 0.17} strokeDasharray={dashed ? `${r * 0.3} ${r * 0.22}` : undefined} />
      {face ? (
        <image href={portrait(champion)} x={x - wide} y={y - wide} width={wide * 2} height={wide * 2} clipPath="url(#round)" transform={`translate(${x} ${y}) scale(.92) translate(${-x} ${-y})`} />
      ) : (
        <use href={`#role-${role ?? "any"}`} x={x - size / 2} y={y - size / 2} width={size} height={size} opacity={lit ? undefined : 0.55} />
      )}
    </g>
  );
}

/** Where somebody died. */
export function Cross({ spot, team, r }: { spot: Spot; team: Team; r: number }) {
  const [x, y] = px(spot);
  const d = `M${x - r} ${y - r}l${2 * r} ${2 * r}M${x + r} ${y - r}l${-2 * r} ${2 * r}`;
  return (
    <g strokeLinecap="round">
      <path d={d} stroke="#010a13" strokeWidth={r} />
      <path d={d} stroke={HUE[team]} strokeWidth={r * 0.5} />
    </g>
  );
}

type Tag = { x: number; y: number; r: number; slot: number; name: string };

/** Names under the pins, or above them, or left out: never on top of each other or on another pin. */
function Names({ pins, k }: { pins: Tag[]; k: number }) {
  const above = useRef(new Map<number, boolean>()); // stays where it is while it can, so names don't jump
  const placed: { x: number; y: number; width: number }[] = [];
  const height = 17 * k;
  return pins.map(({ x, y, r, slot, name }) => {
    const width = name.length * 9.4 * k;
    const free = (up: boolean): number | null => {
      const at = y + (up ? -1 : 1) * r * 1.62;
      const onPin = pins.some((p) => p.slot !== slot && Math.abs(p.x - x) < width / 2 + p.r * 0.8 && Math.abs(p.y - at) < height / 2 + p.r * 0.8);
      const onName = placed.some((q) => Math.abs(q.x - x) < (q.width + width) / 2 && Math.abs(q.y - at) < height);
      return onPin || onName ? null : at;
    };
    const first = above.current.get(slot) ?? false;
    const [same, other] = [free(first), free(!first)];
    const at = same ?? other;
    if (at === null) return null;
    above.current.set(slot, same === null ? !first : first);
    placed.push({ x, y: at, width });
    return <text key={slot} className="n" x={x} y={at} fontSize={17 * k} fontWeight="600" fill="#f0e6d2" stroke="#010a13" strokeWidth={4.5 * k} paintOrder="stroke">{name}</text>;
  });
}

export const corner = (scene: Scene, id: string, k: number): [number, number] | null => {
  const path = scene.players.find((p) => p.id === id)?.path;
  if (!path) return null;
  const [x, y] = px(path[path.length - 1]);
  return [x + 21 * k, y - 21 * k];
};

/** The coach's own drawing. It fades towards where each route starts, so the direction shows. `off` gets the remove button. */
export function Drawing({ scene, k = 1, current = null, off = null }: { scene: Scene; k?: number; current?: string | null; off?: string | null }) {
  const players = [...scene.players].sort((a, b) => Number(a.id === current) - Number(b.id === current));
  const button = off && corner(scene, off, k);
  const arm = 5 * k;
  return (
    <>
      {players.map(({ id, team, path }) => path.length > 1 && <Trail key={id} road={drawnRoad(path)} from={0} to={path.length - 1} life={path.length - 1} team={team} width={8 * k} low={0.25} />)}
      {players.map(({ id, team, role, path }) => {
        const end = path[path.length - 1];
        const [x, y] = px(end);
        return (
          <g key={id}>
            <Dot spot={end} team={team} role={role} r={21 * k} />
            {id === current && <circle cx={x} cy={y} r={28 * k} fill="none" stroke="#f0e6d2" strokeWidth={3 * k} />}
          </g>
        );
      })}
      {button && (
        <g>
          <circle cx={button[0]} cy={button[1]} r={13 * k} fill="#1e2328" stroke="#f0e6d2" strokeWidth={2 * k} />
          <path d={`M${button[0] - arm} ${button[1] - arm}l${2 * arm} ${2 * arm}M${button[0] + arm} ${button[1] - arm}l${-2 * arm} ${2 * arm}`} stroke="#f0e6d2" strokeWidth={2.6 * k} strokeLinecap="round" />
        </g>
      )}
    </>
  );
}

/** The drawing as a dotted line under a result, to compare the two. */
function Ghost({ scene, k, turned }: { scene: Scene; k: number; turned: boolean }) {
  return (
    <g opacity=".75" fill="none" stroke="#ffe08a" strokeWidth={4 * k} strokeLinecap="round">
      {scene.players.map(({ id, path }) => {
        const road = drawnRoad(path.map((p) => ({ ...p, ...turn(p, turned) })));
        const [x, y] = px(road.spots[0]!);
        return path.length > 1
          ? <path key={id} d={pen(road, 0, path.length - 1)} strokeDasharray={`${0.5 * k} ${11 * k}`} />
          : <circle key={id} cx={x} cy={y} r={33 * k} strokeDasharray={`${0.5 * k} ${10 * k}`} />;
      })}
    </g>
  );
}

export type Fate = { kind: "here" | "gliding" | "lost" | "dead"; spot: Spot } | null;

/** Where to show one player, or null if nothing is known. Someone killed since they were last seen is dead, not lost. */
export function fateOf(clip: Clip, slot: number, t: number): Fate {
  const track = clip.tracks[slot];
  const second = t - clip.start;
  const seen = seenAt(track, second, clip.walk);
  if (seen.kind === "here") return { kind: track.source[Math.floor(second)] === 0 ? "gliding" : "here", spot: seen.spot };
  const fell = clip.events.findLast((e) => e.kind === "kill" && e.target === slot && e.t <= t);
  if (fell && !track.respawns.some((s) => s + clip.start > fell.t && s <= second)) {
    if (fell.u != null && fell.v != null) return { kind: "dead", spot: { u: fell.u, v: fell.v } };
  }
  return seen.kind === "lost" && seen.lastSeen ? { kind: "lost", spot: seen.lastSeen } : null;
}

type FiguresProps = {
  clip: Clip; t: number; k: number; lit: Set<number>; from: number; life: number;
  watching?: boolean; names?: boolean; hot?: number | null; turned?: boolean; ghost?: Scene | null;
};

/** Everyone at one moment. The players the coach asked about are bright, and paths fade with age. */
export function Figures({ clip, t, k, lit, from, life, watching = false, names = false, hot = null, turned = false, ghost = null }: FiguresProps) {
  const roads = roadsOf(clip, turned);
  const second = t - clip.start;
  const hue = (team: Team): Team => (turned ? foe(team) : team);
  const bright = (slot: number): boolean => lit.has(slot) || names || slot === hot;
  const slots = clip.players.map((_, slot) => slot).sort((a, b) => Number(lit.has(a)) - Number(lit.has(b)) || Number(a === hot) - Number(b === hot));
  const found = slots.flatMap((slot) => {
    const fate = fateOf(clip, slot, t);
    return fate ? [{ slot, ...fate, spot: turn(fate.spot, turned) }] : [];
  });
  const size = (slot: number): number => (watching ? (bright(slot) ? 23 : 19) : bright(slot) ? 21 : 17) * k;
  const tags = names ? found.filter((f) => f.kind !== "dead").reverse().map(({ slot, spot }): Tag => {
    const [x, y] = px(spot);
    return { x, y, r: size(slot), slot, name: clip.players[slot].name };
  }) : [];
  return (
    <>
      {ghost && <Ghost scene={ghost} k={k} turned={turned} />}
      {slots.map((slot) => (watching || lit.has(slot)) && (
        <g key={slot} opacity={hot !== null ? (slot === hot ? 1 : 0.25) : bright(slot) ? 1 : 0.6}>
          <Trail road={roads[slot]} from={from - clip.start} to={second} life={life} team={hue(clip.players[slot].team)}
            width={(watching ? (lit.has(slot) ? 7 : 5) : 8.5) * k} beads={watching && bright(slot)} />
        </g>
      ))}
      {watching && clip.events.map((e, i) => {
        if (e.kind !== "kill" || t < e.t || t >= e.t + KILL_S || e.u == null || e.v == null) return null;
        const [x, y] = px(turn({ u: e.u, v: e.v }, turned));
        const passed = (t - e.t) / KILL_S;
        return <circle key={i} cx={x} cy={y} r={(20 + 60 * passed) * k} fill="none" stroke="#f0e6d2" strokeWidth={5 * k * (1 - passed)} opacity={1 - passed} />;
      })}
      {found.map(({ slot, kind, spot }) => {
        const { team, role, champion } = clip.players[slot];
        const r = size(slot);
        const look = { spot, team: hue(team), role, r, lit: bright(slot), champion: watching ? champion : undefined };
        if (kind === "dead") {
          return <g key={slot}>{watching && <Dot {...look} opacity={0.4} />}<Cross spot={spot} team={hue(team)} r={11 * k} /></g>;
        }
        const [x, y] = px(spot);
        return (
          <g key={slot}>
            <Dot {...look} dashed={kind !== "here"} opacity={kind === "lost" ? 0.5 : undefined} />
            {slot === hot && <circle cx={x} cy={y} r={r * 1.32} fill="none" stroke="#f0e6d2" strokeWidth={3 * k} />}
          </g>
        );
      })}
      {names && <Names pins={tags} k={k} />}
    </>
  );
}

/** The player, or the point on their path, closest to the pointer. */
export function pointedAt(clip: Clip, spot: Spot, t: number, life: number, reach: number, turned: boolean): { slot: number; t: number } | null {
  const now = t - clip.start;
  let best: { slot: number; t: number; far: number } | null = null;
  for (const [slot, road] of roadsOf(clip, turned).entries()) {
    const steps = [now];
    for (let s = Math.floor(now - 0.01); s >= Math.max(0, now - life * 0.85); s--) steps.push(s);
    for (const s of steps) {
      const at = along(road, s);
      if (!at) continue;
      const far = Math.hypot(at.u - spot.u, at.v - spot.v) / (s === now ? 2 : 1); // the pin itself is easier to hit
      if (far < reach && (!best || far < best.far)) best = { slot, t: s + clip.start, far };
    }
  }
  return best && { slot: best.slot, t: best.t };
}

export const levelOf = (clip: Clip, slot: number, t: number): number => hudAt(clip.hud, t).players[slot].level ?? 1;
