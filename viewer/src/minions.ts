/** Simulated minion waves. The feed has no minions, so these come from the patch's rules only. */
import type { MinionRules, Team } from "./api";
import type { Spot } from "./playback";

export type Wave = Spot & { team: Team };

const FIGHT_S = 15; // how long two waves stay in the middle after they meet

// Lanes from our base to theirs, as shares of the map. Bot is the mirror image of top.
const TOP: Spot[] = [{ u: 0.11, v: 0.13 }, { u: 0.09, v: 0.3 }, { u: 0.09, v: 0.82 }, { u: 0.18, v: 0.91 }, { u: 0.7, v: 0.91 }, { u: 0.87, v: 0.89 }];
export const LANES: Spot[][] = [TOP, [{ u: 0.12, v: 0.12 }, { u: 0.88, v: 0.88 }], TOP.map(({ u, v }) => ({ u: v, v: u }))];

const lengthOf = (path: Spot[]) => path.slice(1).reduce((sum, p, i) => sum + Math.hypot(p.u - path[i].u, p.v - path[i].v), 0);

function along(path: Spot[], distance: number): Spot {
  let left = distance;
  for (let i = 1; i < path.length; i++) {
    const [a, b] = [path[i - 1], path[i]];
    const step = Math.hypot(b.u - a.u, b.v - a.v);
    if (left <= step) return { u: a.u + (left / step) * (b.u - a.u), v: a.v + (left / step) * (b.v - a.v) };
    left -= step;
  }
  return path[path.length - 1];
}

/** Waves march at a steady speed, meet halfway and are gone soon after. Towers and players don't affect them. */
export function wavesAt(rules: MinionRules, t: number): Wave[] {
  const waves: Wave[] = [];
  const gap = (at: number) => rules.every.filter(([from]) => from <= at).at(-1)![1];
  const longest = Math.max(...LANES.map(lengthOf)) / 2 / rules.speed + FIGHT_S;
  for (let spawn = rules.first_wave; spawn <= t; spawn += gap(spawn)) {
    if (t - spawn > longest) continue;
    for (const lane of LANES) {
      const half = lengthOf(lane) / 2;
      const walked = (t - spawn) * rules.speed;
      if (walked > half + FIGHT_S * rules.speed) continue;
      waves.push({ team: "us", ...along(lane, Math.min(walked, half)) });
      waves.push({ team: "them", ...along([...lane].reverse(), Math.min(walked, half)) });
    }
  }
  return waves;
}
