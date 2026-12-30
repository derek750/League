import { useId } from "react";
import type { Clip } from "../api";
import { patchName } from "../economy";
import { clock, TIMER_NAME } from "../playback";

export const patchLabel = (patch?: string | null) => patch ? `Patch ${patchName(patch)}` : "Patch unknown";

/** Show the actual schedule used by this replay, including objectives absent on this patch. */
export function Patch({ clip }: { clip: Clip }) {
  const id = useId();
  const version = clip.game.patch;
  const first = clip.countdowns.filter((timer) => timer.start === 0).sort((a, b) => a.spawns - b.spawns);
  const atakhan = first.some((timer) => timer.kind === "atakhan");
  return (
    <>
      <button className="patch-label" popoverTarget={id} title="View patch and objective rules">
        {patchLabel(version)} <span aria-hidden>⌄</span>
      </button>
      <section className="patch-info" popover="auto" id={id} aria-label="Patch details">
        <header>
          <h2>{patchLabel(version)}</h2>
          <button className="quiet" popoverTarget={id} popoverTargetAction="hide" aria-label="Close patch details">×</button>
        </header>
        <p className="sub">{version ? `Match version ${version} · ${clip.game.date}` : "No version recorded for this game."}</p>
        {clip.timer_patch ? (
          <>
            <h3>First spawns</h3>
            <ul>
              {first.map((timer) => (
                <li key={timer.kind}>{TIMER_NAME[timer.kind] ?? timer.kind} <time>{clock(timer.spawns)}</time></li>
              ))}
              {!atakhan && <li>Atakhan <span className="sub">Removed in 26.1</span></li>}
            </ul>
            <p className="sub">Timer rules since patch {patchName(clip.timer_patch)}</p>
          </>
        ) : <p className="sub">No timer rules available for this patch.</p>}
        <p className="sub">{clip.stats_patch ? `Champion and item stats from patch ${patchName(clip.stats_patch)}` : "Champion and item stats unavailable"}</p>
      </section>
    </>
  );
}
