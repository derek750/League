import type { Clip } from "../api";
import { clock, TIMER_NAME, timersAt } from "../playback";

/** Every objective still to come, including any with no fixed place on the map. */
export function Timers({ clip, second }: { clip: Clip; second: number }) {
  const timers = timersAt(clip, second);
  if (!timers.length) return null;
  return (
    <section className="timers" aria-label="Objective timers">
      <h2>Next up</h2>
      <ul>
        {timers.map((t) => <li key={t.kind}>{TIMER_NAME[t.kind] ?? t.kind} <time>{clock(t.left)}</time></li>)}
      </ul>
      <p className="sub">Worked out from patch rules, not recorded.</p>
    </section>
  );
}
