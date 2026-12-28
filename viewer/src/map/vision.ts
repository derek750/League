/**
 * What one team can see: its champions, buildings and wards, blocked by walls.
 * Recorded clips have no wards and no minion positions, so this is the least a team saw, not all of it.
 */
import type { Spot } from "../playback";

/** Sight radius in shares of the map: map units / 15350. */
export const SIGHT = { champion: 1200 / 15350, tower: 1350 / 15350, ward: 900 / 15350 };

export type Source = { spot: Spot; radius: number };
export type Walls = (spot: Spot) => boolean;

const RAYS = 180;
const STEP = 0.004;
// A source on the very edge of a wall, or a gliding estimate inside one, still sees out.
const OWN = 0.012;

/** The outline of what one source sees. */
export function sight({ spot, radius }: Source, walls: Walls): Spot[] {
  return Array.from({ length: RAYS }, (_, ray) => {
    const angle = (2 * Math.PI * ray) / RAYS;
    const [du, dv] = [Math.cos(angle), Math.sin(angle)];
    let far = 0;
    while (far < radius) {
      const next = Math.min(radius, far + STEP);
      const at = { u: spot.u + next * du, v: spot.v + next * dv };
      if (next > OWN && walls(at)) break;
      far = next;
    }
    return { u: spot.u + far * du, v: spot.v + far * dv };
  });
}

/** Whether any source sees a spot: close enough, with nothing in between. */
export function sees(sources: Source[], target: Spot, walls: Walls): boolean {
  return sources.some(({ spot, radius }) => {
    const far = Math.hypot(target.u - spot.u, target.v - spot.v);
    if (far > radius) return false;
    for (let step = STEP; step < far; step += STEP) {
      const at = { u: spot.u + ((target.u - spot.u) * step) / far, v: spot.v + ((target.v - spot.v) * step) / far };
      if (step > OWN && step < far - OWN && walls(at)) return false;
    }
    return true;
  });
}
