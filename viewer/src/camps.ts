/** When each jungle camp is due. Only scuttle kills are recorded, so the other camps are timed by the coach. */
import type { Clip } from "./api";
import type { Spot } from "./playback";
import { CAMPS, type Camp } from "./map/terrain";

/** Camps the coach marked as cleared, by camp id: the game seconds. */
export type Cleared = Record<string, number[]>;

export type CampState = Camp & { left: number | null; yours: boolean };

const running = (cleared: Cleared, camp: Camp, again: number, t: number): number | undefined =>
  cleared[camp.id]?.filter((at) => at <= t && t < at + again).pop();

/** Every camp with the seconds until it is due. null means nothing is known: it may or may not be up. */
export function campsAt(clip: Clip, t: number, cleared: Cleared): CampState[] {
  const rules = clip.camps;
  if (!rules) return CAMPS.map((camp) => ({ ...camp, left: null, yours: false }));
  return CAMPS.map((camp) => {
    const first = rules.first[camp.kind];
    if (t < first) return { ...camp, left: Math.ceil(first - t), yours: false };
    const mine = running(cleared, camp, rules.again[camp.kind], t);
    if (mine !== undefined) return { ...camp, left: Math.ceil(mine + rules.again[camp.kind] - t), yours: true };
    const side = camp.id === "scuttle-top" ? "top" : camp.id === "scuttle-bot" ? "bot" : null;
    const kill = clip.scuttles.find((s) => s.kind === side && s.start <= t && t < s.spawns);
    return { ...camp, left: kill ? Math.ceil(kill.spawns - t) : null, yours: false };
  });
}

/** A click on a camp: start its timer now, or take back the one that is running. */
export function toggleCamp(clip: Clip, t: number, cleared: Cleared, camp: Camp): Cleared {
  const rules = clip.camps;
  if (!rules || t < rules.first[camp.kind]) return cleared;
  const mine = running(cleared, camp, rules.again[camp.kind], t);
  const times = cleared[camp.id] ?? [];
  const next = mine === undefined ? [...times, Math.floor(t)].sort((a, b) => a - b) : times.filter((at) => at !== mine);
  return { ...cleared, [camp.id]: next };
}

/** Manual timers follow the original game clock in both the replay and its editable scenes. */
export type CampControls = {
  cleared?: Cleared;
  onCamp: (clip: Clip, t: number, camp: Camp) => void;
};

export function campAt(camps: CampState[], at: Spot, reach: number): CampState | undefined {
  return camps.find((c) => Math.hypot(c.spot.u - at.u, c.spot.v - at.v) <= reach);
}
