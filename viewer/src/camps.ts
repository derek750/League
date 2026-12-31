/** Jungle timers from observed clears or short gold and position windows. */
import type { Clip, Track } from "./api";
import { patchName } from "./economy";
import { OBSERVED } from "./playback";
import { CAMPS, mirrorSpot, type Camp, type CampKind } from "./map/terrain";

export type CampState = Camp & { left: number | null; estimated: boolean };
const bounty: Partial<Record<CampKind, number>> = { blue: 90, red: 90, gromp: 80 };
const payoutEvents = new Set(["plate", "tower", "inhibitor", "nexus", "dragon", "elder", "baron", "herald", "grub", "atakhan"]);
const nearCamp = 650 / 15350;
const estimateCache = new WeakMap<Clip, Map<string, number[]>>();

function stayedNear(track: Track, from: number, to: number, camp: Camp, mirrored: boolean) {
  const spot = mirrored ? mirrorSpot(camp.spot) : camp.spot;
  let observed = false;
  for (let i = from; i <= to; i++) {
    const u = track.u[i], v = track.v[i];
    if (!track.source[i] || !track.alive[i] || u == null || v == null || Math.hypot(u - spot.u, v - spot.v) > nearCamp) return false;
    observed ||= track.source[i] === OBSERVED;
  }
  return observed;
}

/** Only a short, covered window can start an estimate. No later sightings backfill a data cut. */
function estimateClears(clip: Clip): Map<string, number[]> {
  const estimates = new Map<string, number[]>();
  const patch = clip.game?.patch && patchName(clip.game.patch);
  const season = patch?.startsWith("26.") ? 26 : patch?.startsWith("25.") ? 25 : null;
  if (!clip.camps || !season || !clip.purses?.length) return estimates;
  const passiveStarts = season === 26 ? 65 : 100;
  const earnedPassively = (t: number) => Math.max(0, t - passiveStarts) * 2.04;
  const candidates = CAMPS.filter((camp) => bounty[camp.kind] != null);
  const clears: { id: string; t: number; again: number }[] = [];
  const events = clip.events.filter((e) => payoutEvents.has(e.kind) || e.kind === "kill");
  for (const [slot, purse] of clip.purses.entries()) {
    const who = clip.players[slot], track = clip.tracks[slot];
    if (!who || !track) continue;
    // Bonus treats and the later jungle quest can appear in the same gold update.
    const bonuses = who.role === "jungle" ? (season === 26 ? [0, 10, 20, 30] : [0, 20]) : [0];
    let eventIndex = 0;
    for (let j = 1; j < purse.t.length; j++) {
      const before = purse.t[j - 1], t = purse.t[j];
      if (before < clip.start || t > clip.end || t - before < 1 || t - before > 4) continue;
      const gold = purse.earned[j] - purse.earned[j - 1] - (earnedPassively(t) - earnedPassively(before));
      if (gold < 75) continue;
      while (eventIndex < events.length && events[eventIndex].t < before - 1) eventIndex++;
      let otherPayout = false;
      for (let k = eventIndex; k < events.length && events[k].t <= t; k++) {
        const event = events[k];
        if (event.kind !== "kill" || event.actor === slot || event.assists.includes(slot)) {
          otherPayout = true;
          break;
        }
      }
      if (otherPayout) continue;
      const matches = candidates.filter((camp) =>
        before >= clip.camps!.first[camp.kind] &&
        bonuses.some((bonus) => Math.abs(gold - bounty[camp.kind]! - bonus) <= 5) &&
        stayedNear(track, before - clip.start, t - clip.start, camp, clip.view === 1));
      if (matches.length === 1) clears.push({ id: matches[0].id, t, again: clip.camps.again[matches[0].kind] });
    }
  }
  for (const { id, t, again } of clears.sort((a, b) => a.t - b.t)) {
    const times = estimates.get(id) ?? [];
    if (t < (times.at(-1) ?? -Infinity) + again) continue;
    times.push(t);
    estimates.set(id, times);
  }
  return estimates;
}

/** After the timer expires the camp is treated as up until there is another usable clear. */
export function campsAt(clip: Clip, t: number, showTimers = true): CampState[] {
  const rules = clip.camps;
  if (!rules || !showTimers) return CAMPS.map((camp) => ({ ...camp, left: null, estimated: false }));
  let estimates = estimateCache.get(clip);
  if (!estimates) {
    estimates = estimateClears(clip);
    estimateCache.set(clip, estimates);
  }
  return CAMPS.map((camp) => {
    const first = rules.first[camp.kind];
    if (t < first) return { ...camp, left: Math.ceil(first - t), estimated: false };
    const side = camp.id === "scuttle-top" ? "top" : camp.id === "scuttle-bot" ? "bot" : null;
    const kill = clip.scuttles.findLast((s) => s.kind === side && s.start <= t && t < s.spawns);
    if (kill) return { ...camp, left: Math.ceil(kill.spawns - t), estimated: false };
    const again = rules.again[camp.kind];
    const estimate = estimates.get(camp.id)?.findLast((at) => at <= t && t < at + again);
    return { ...camp, left: estimate == null ? null : Math.ceil(estimate + again - t), estimated: estimate != null };
  });
}
