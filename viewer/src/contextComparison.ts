/** Both recordings share an elapsed clock, including their lead-in and early end. */
import type { Clip } from "./api";
import { teamGold } from "./economy";
import { recordingGaps } from "./playback";

export function comparisonWindow(source: Clip, at: number, match: Clip, anchor: number, duration: number) {
  return {
    from: -Math.min(10, at - source.start, anchor - match.start) || 0,
    to: Math.max(0, Math.min(duration, source.end - at, match.end - anchor)),
  };
}

export function outcome(clip: Clip, anchor: number, elapsed: number, cuts = recordingGaps(clip)) {
  const end = anchor + Math.max(0, elapsed);
  // Half-open interval: an event already in the starting state is not earned again.
  const events = clip.events.filter((event) => event.t > anchor && event.t <= end);
  const gains = (["us", "them"] as const).map((team) => {
    const before = teamGold(clip, team, anchor), after = teamGold(clip, team, end);
    return { team, gold: before == null || after == null ? null : after - before,
      plates: events.filter((event) => event.kind === "plate" && event.team === team).length };
  });
  const gaps = cuts.filter((gap) => gap.start < end && gap.end > anchor);
  return { events: events.filter((event) => ["tower", "plate", "dragon", "herald", "baron", "grub", "atakhan", "inhibitor"].includes(event.kind)), gains, gaps };
}
