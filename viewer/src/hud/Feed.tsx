import { memo, useId, useState } from "react";
import type { Clip, ClipEvent } from "../api";
import { drake, portrait } from "../map/art";
import { clock } from "../playback";

const DID: Record<string, string> = {
  tower: "destroyed a tower", plate: "took a plate", inhibitor: "destroyed an inhibitor", nexus: "won the game", dragon: "took the dragon",
  baron: "took Baron", herald: "took Herald", grub: "took a Voidgrub", atakhan: "took Atakhan",
};
export const IN_FEED = (e: ClipEvent): boolean => e.kind === "kill" || e.kind in DID;

export function describe(clip: Clip, e: ClipEvent): string {
  const name = (slot: number | null | undefined) => (slot == null ? null : clip.players[slot].champion);
  if (e.kind === "kill") {
    const helpers = e.assists.length ? ` (+${e.assists.length})` : "";
    return `${name(e.actor) ?? "The map"}${helpers} killed ${name(e.target) ?? "a player"}`;
  }
  const who = name(e.actor) ?? (e.team ? clip[e.team].name : "Someone");
  return `${who} ${e.kind === "dragon" && e.detail ? `took the ${e.detail} dragon` : DID[e.kind]}`;
}

const TOOK: Record<string, string> = {
  tower: "Tower", plate: "Plate", inhibitor: "Inhibitor", nexus: "Nexus", dragon: "Dragon", baron: "Baron", herald: "Herald", grub: "Voidgrub", atakhan: "Atakhan",
};

function Who({ clip, slot, art }: { clip: Clip; slot: number | null | undefined; art: boolean }) {
  if (slot == null) return null;
  const { champion, team } = clip.players[slot];
  return (
    <span className={`face ${team}`}>
      {champion.slice(0, 2)}
      {art && <img src={portrait(champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
    </span>
  );
}

const SHOWN = 6;

export const Feed = memo(function Feed({ clip, second, art, from = clip.start, onSeek }: { clip: Clip; second: number; art: boolean; from?: number; onSeek: (t: number) => void }) {
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  const past = clip.events.filter((e) => IN_FEED(e) && e.t <= second);
  const recent = (expanded ? past : past.filter((e) => e.t > second - 45).slice(-SHOWN)).toReversed();
  return (
    <section className={`feed-panel ${expanded ? "expanded" : ""}`} aria-label="Game event feed">
      <div className="feed-heading">
        <strong>Kill & objective feed</strong>
        <button aria-expanded={expanded} aria-controls={id} onClick={() => setExpanded(!expanded)}>{expanded ? "Recent only" : "Show history"}</button>
      </div>
      {expanded && <p className="feed-scope">Game start to {clock(second)} · newest first</p>}
      <ol id={id} className="feed" aria-label="Kill feed">
        {recent.map((e, i) => (
          <li key={`${e.t}-${i}`} className={e.team ?? ""}>
            <button disabled={e.t < from} onClick={() => onSeek(e.t)} title={describe(clip, e)} aria-label={`${clock(e.t)} ${describe(clip, e)}`}>
              <time>{clock(e.t)}</time>
              <Who clip={clip} slot={e.actor} art={art} />
              {e.kind === "kill" ? (
                <>
                  <svg viewBox="0 0 20 20" width="13" height="13" aria-hidden><path d="M3 3l10 10M17 3L7 13M4 13l4 4M16 13l-4 4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
                  <Who clip={clip} slot={e.target} art={art} />
                  {e.assists.length > 0 && <span className="sub">+{e.assists.length}</span>}
                </>
              ) : (
                <>
                  <span>{TOOK[e.kind]}</span>
                  {art && e.kind === "dragon" && e.detail && <img className="drake" src={drake(e.detail)} alt="" onError={(x) => (x.currentTarget.hidden = true)} />}
                </>
              )}
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
});
