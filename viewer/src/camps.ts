/** Jungle timers from observed clears or short gold and position windows. */
import type { Clip, Track } from "./api";
import { LANES } from "./minions";
import { patchName } from "./economy";
import { OBSERVED, seenAt } from "./playback";
import { CAMPS, mirrorSpot, type Camp, type CampKind } from "./map/terrain";

export type CampState = Camp & { left: number | null; estimated: boolean; down?: boolean };
// Standard Summoner's Rift monster rewards for the supported 2025/2026 seasons.
// Require the whole group; killing only the large monster does not clear a camp.
const rewards: Partial<Record<CampKind, number[]>> = {
  blue: [90], red: [90], gromp: [80], wolves: [55, 15, 15],
  raptors: [35, 8, 8, 8, 8, 8], krugs: [15, 10, 14, 14, 14, 14, 14, 14],
};

/** Numeric countdowns only appear in the last 15 seconds before a known spawn. */
export const campVisible = (camp: CampState): boolean => !camp.down && camp.left == null || campCountdown(camp) != null;

export const campCountdown = (camp: CampState): number | null =>
  camp.left != null && camp.left > 0 && camp.left <= 15 ? camp.left : null;

const transitions = new WeakMap<number[], Map<string, number[]>>();
function advance(mask: number, monsters: number[], gold: number, bonuses: number[], uncertainty = 0, tolerance = 1.5): number[] {
  let cache = transitions.get(monsters);
  if (!cache) { cache = new Map(); transitions.set(monsters, cache); }
  const key = `${mask}/${gold.toFixed(2)}/${bonuses.join(",")}/${uncertainty.toFixed(2)}/${tolerance}`;
  const known = cache.get(key);
  if (known) return known;
  const complete = (1 << monsters.length) - 1;
  const remaining = complete ^ mask;
  const next = [];
  for (let subset = remaining; subset; subset = (subset - 1) & remaining) {
    const base = monsters.reduce((sum, value, i) => sum + ((subset & (1 << i)) ? value : 0), 0);
    const extra = subset & 1 ? bonuses : [0]; // the pet reward belongs to the large monster
    if (extra.some((bonus) => gold - base - bonus <= tolerance && gold + uncertainty - base - bonus >= -tolerance)) next.push(mask | subset);
  }
  cache.set(key, next);
  return next;
}
const payoutEvents = new Set(["plate", "tower", "inhibitor", "nexus", "dragon", "elder", "baron", "herald", "grub", "atakhan"]);
// Standard Rift, seasons 25 and 26. Riot patch 12.22 leash distances
// describe monsters, not the champion. Allow 500 units for attacks/spells
// and 200 for movement between samples. These allowances are estimates.
const mapSize = 15350;
const kiteRange = (camp: Camp) => (camp.kind === "gromp" ? 450 : 650) + 500 + 200;

// Keep the extended reach away from the same wave paths drawn by the viewer.
function nearWavePath(u: number, v: number): boolean {
  return LANES.some((lane) => lane.some((a, i) => {
    const b = lane[i + 1];
    if (!b) return false;
    const x = b.u - a.u, y = b.v - a.v;
    const t = Math.max(0, Math.min(1, ((u - a.u) * x + (v - a.v) * y) / (x * x + y * y)));
    return Math.hypot(u - a.u - t * x, v - a.v - t * y) * mapSize < 700;
  }));
}

const estimateCache = new WeakMap<Clip, Map<string, number[]>>();

/** When the camp sighting supporting a reward becomes known. Never backdate a clear
 * using a future position: a short bridged gap is usable only once its end is observed. */
function rewardSighting(track: Track, to: number, camp: Camp, clip: Clip): number | null {
  const spot = clip.view === 1 ? mirrorSpot(camp.spot) : camp.spot;
  const nearby = (u: number | null, v: number | null) => {
    if (u == null || v == null) return false;
    const distance = Math.hypot(u - spot.u, v - spot.v) * mapSize;
    return distance <= 900 || (distance <= kiteRange(camp) && !nearWavePath(u, v));
  };
  if (track.source[to] === OBSERVED) return track.alive[to] && nearby(track.u[to], track.v[to]) ? clip.start + to : null;
  const seen = seenAt(track, to, clip.walk);
  if (seen.kind !== "here" || !nearby(seen.spot.u, seen.spot.v)) return null;
  if (!clip.walk) return null;
  let before = to, after = to;
  while (before >= 0 && to - before <= clip.walk.gap_s && track.source[before] !== OBSERVED) before--;
  while (after < track.source.length && after - to <= clip.walk.gap_s && track.source[after] !== OBSERVED) after++;
  if (before < 0 || after >= track.source.length || after - before > clip.walk.gap_s) return null;
  if (!track.alive[before] || !track.alive[after] || !nearby(track.u[before], track.v[before]) || !nearby(track.u[after], track.v[after])) return null;
  return clip.start + after;
}

/** Once a large monster is definitely dead, leftover small monsters despawn
 * after combat ends. Use a freshly observed departure and the 10-second grace;
 * never treat a missing position or continued fighting as a departure. */
function leftoverClear(clip: Clip, track: Track, camp: Camp, rewardTime: number): number | null {
  const spot = clip.view === 1 ? mirrorSpot(camp.spot) : camp.spot;
  const near = (other: Track, i: number, radius: number) => other.source[i] && other.alive[i] && other.u[i] != null && other.v[i] != null && Math.hypot(other.u[i]! - spot.u, other.v[i]! - spot.v) <= radius / mapSize;
  for (let t = rewardTime + 1; t <= Math.min(clip.end - 10, rewardTime + 30); t++) {
    const i = t - clip.start;
    if (track.source[i] !== OBSERVED || !track.alive[i] || track.u[i] == null || track.v[i] == null || near(track, i, kiteRange(camp))) continue;
    let fighting = false;
    for (let later = t; later <= t + 10 && !fighting; later++) {
      fighting = clip.tracks.some((other) => near(other, later - clip.start, kiteRange(camp)));
    }
    if (!fighting) return t + 10;
  }
  return null;
}

/** Match bounded reward windows to fresh camp sightings. Missing reward-time positions cannot start a clear. */
function estimateClears(clip: Clip): Map<string, number[]> {
  const estimates = new Map<string, number[]>();
  const patch = clip.game?.patch && patchName(clip.game.patch);
  const season = patch?.startsWith("26.") ? 26 : patch?.startsWith("25.") ? 25 : null;
  if (!clip.camps || !season || !clip.purses?.length) return estimates;
  const passiveStarts = season === 26 ? 65 : 100;
  // 25.19 fixed leftovers failing to despawn when the large monster was kited
  // far from its spawn. Avoid relying on that behavior in earlier patches.
  const useLeftovers = season === 26 || Number(patch!.split(".")[1]) >= 19;
  const earnedPassively = (t: number) => Math.max(0, t - passiveStarts) * 2.04;
  const candidates = CAMPS.filter((camp) => rewards[camp.kind] != null);
  const clears: { id: string; t: number; again: number }[] = [];
  const events = clip.events.filter((e) => payoutEvents.has(e.kind) || e.kind === "kill");
  for (const [slot, purse] of clip.purses.entries()) {
    const who = clip.players[slot], track = clip.tracks[slot];
    if (!who || !track) continue;
    const jungle = who.role === "jungle";
    const unavailableUntil = new Map<string, number>();
    let eventIndex = 0;
    let progress: { id: string; masks: Map<number, number>; proof: number } | undefined;
    for (let j = 1; j < purse.t.length; j++) {
      const before = purse.t[j - 1], t = purse.t[j];
      if (before < clip.start || t > clip.end || t - before < 1 || t - before > 20) { progress = undefined; continue; }
      const passive = earnedPassively(t) - earnedPassively(before);
      const gold = purse.earned[j] - purse.earned[j - 1] - passive;
      // Sparse snapshots do not pin down when passive income reached the reported
      // total. Keep the possible reward range and require an unambiguous full group.
      const uncertainty = t - before > 4 ? passive : 0;

      while (eventIndex < events.length && events[eventIndex].t < before - 1) eventIndex++;
      let otherPayout = false;
      for (let k = eventIndex; k < events.length && events[k].t <= t; k++) {
        const event = events[k];
        // Enemy structure and objective payouts cannot explain our gold.
        if (event.team && who.team && event.team !== who.team) continue;
        if (event.kind !== "kill" || event.actor === slot || event.assists.includes(slot)) {
          otherPayout = true;
          break;
        }
      }
      if (otherPayout) { progress = undefined; continue; }
      // Passive updates do not interrupt a multi-monster clear.
      if (gold < 5) continue;
      const i = t - clip.start;
      // The 26.1 extra 10 gold requires a completed jungle quest. It cannot
      // turn an opening Gromp into a 90-gold buff payout.
      const opening = t < clip.camps.first.blue + 60;
      const bonuses = !jungle ? [0] : season === 26 && !opening ? [0, 10, 20, 30] : [0, 20];
      const matches = [];
      for (const camp of candidates) {
        if (before < clip.camps.first[camp.kind] || t < (unavailableUntil.get(camp.id) ?? 0)) continue;
        const from = before - clip.start;
        const sighting = rewardSighting(track, i, camp, clip);
        // Gold can land one snapshot after a kill. Only use the start of
        // that interval for a close reward match with two live observations.
        const delayed = sighting === null;
        if (delayed && (!jungle || track.source[i] !== OBSERVED || !track.alive[i] ||
            track.source[from] !== OBSERVED || rewardSighting(track, from, camp, clip) === null ||
            track.respawns?.some((r) => r > from && r <= i))) continue;
        const previous = progress?.id === camp.id ? progress.masks : new Map<number, number>();
        for (const [mask, start] of previous) if (t - start > 20) previous.delete(mask);
        const proof = Math.max(previous.size ? progress?.proof ?? t : t, sighting ?? t);
        const monsters = rewards[camp.kind]!;
        const next = new Map<number, number>();
        previous.set(0, before);
        // Integer gold updates can straddle a passive income tick. Prefer
        // matches within one tick over ones requiring the full sparse window.
        let precise = false;
        for (const [mask, start] of previous) {
          const close = advance(mask, monsters, gold, bonuses, 0, 3);
          if (close.length) precise = true;
          // Wolves often pay both small wolves together, then the large one.
          // Prefer a tick-adjusted match to a hypothetical larger sparse payout.
          const wolfMatch = camp.kind === "wolves" && close.length > 0;
          const possible = delayed || wolfMatch || (jungle && monsters.length === 1 && (opening || close.length))
            ? close : advance(mask, monsters, gold, bonuses, uncertainty);
          for (const advanced of possible) next.set(advanced, Math.min(next.get(advanced) ?? Infinity, start));
        }
        if (!next.size) continue;
        // A last payment can also start a brand new partial group. That
        // shorter explanation must not invalidate a longer complete sequence.
        const complete = (1 << monsters.length) - 1;
        const started = next.get(complete);
        const full = started != null && ![...next].some(([mask, start]) => mask !== complete && start <= started);
        if (delayed && !full) continue;
        // Use the closest observed approach to break ties between equally
        // strong reward matches for adjacent camps.
        const spot = clip.view === 1 ? mirrorSpot(camp.spot) : camp.spot;
        let distance = Infinity;
        for (let k = Math.max(0, Math.min(from, i - 4)); k <= proof - clip.start; k++) {
          if (track.source[k] !== OBSERVED || !track.alive[k] || track.u[k] == null || track.v[k] == null) continue;
          distance = Math.min(distance, Math.hypot(track.u[k]! - spot.u, track.v[k]! - spot.v));
        }
        const continuing = [...next.values()].some((start) => start < before);
        matches.push({ camp, next, monsters, proof, distance, continuing, precise, full, delayed });
      }
      progress = undefined;
      matches.sort((a, b) => Number(b.continuing) - Number(a.continuing)
        || Number(b.precise) - Number(a.precise)
        || Number(b.full) - Number(a.full)
        || Number(a.delayed) - Number(b.delayed)
        || a.distance - b.distance);
      if (matches.length) {
        const { camp, next, monsters, proof, full } = matches[0];
        if (full) {
          unavailableUntil.set(camp.id, proof + clip.camps.again[camp.kind]);
          clears.push({ id: camp.id, t: proof, again: clip.camps.again[camp.kind] });
        } else {
          progress = { id: camp.id, masks: next, proof };
          // Missing mini-monster payouts need not leave a camp up forever.
          // Every surviving interpretation must include the large monster kill.
          if (useLeftovers && monsters.length > 1 && next.size > 0 && [...next.keys()].every((mask) => mask & 1)) {
            const departed = leftoverClear(clip, track, camp, proof);
            if (departed != null) clears.push({ id: camp.id, t: departed, again: clip.camps.again[camp.kind] });
          }
        }
      }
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
  if (!rules) return CAMPS.map((camp) => ({ ...camp, left: null, estimated: false }));
  let estimates = estimateCache.get(clip);
  if (!estimates) {
    estimates = estimateClears(clip);
    estimateCache.set(clip, estimates);
  }
  return CAMPS.map((camp): CampState => {
    const first = rules.first[camp.kind];
    if (t < first) return { ...camp, left: Math.ceil(first - t), estimated: false };
    const side = camp.id === "scuttle-top" ? "top" : camp.id === "scuttle-bot" ? "bot" : null;
    const kill = clip.scuttles.findLast((s) => s.kind === side && s.start <= t && t < s.spawns);
    if (kill) return { ...camp, left: Math.ceil(kill.spawns - t), estimated: false };
    const again = rules.again[camp.kind];
    const estimate = estimates.get(camp.id)?.findLast((at) => at <= t && t < at + again);
    return { ...camp, left: estimate == null ? null : Math.ceil(estimate + again - t), estimated: estimate != null };
  }).map((camp) => ({ ...camp, down: camp.left != null, left: showTimers ? camp.left : null }));
}
