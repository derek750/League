import { memo } from "react";
import type { Clip, ClipEvent } from "../api";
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

const SHOWN = 6;

export const Feed = memo(function Feed({ clip, second, onSeek }: { clip: Clip; second: number; onSeek: (t: number) => void }) {
  const recent = clip.events.filter((e) => IN_FEED(e) && e.t <= second && e.t > second - 45).slice(-SHOWN).reverse();
  return (
    <ol className="feed" aria-label="Kill feed">
      {recent.map((e, i) => (
        <li key={`${e.t}-${i}`} className={e.team ?? ""}>
          <button onClick={() => onSeek(e.t)}><time>{clock(e.t)}</time> {describe(clip, e)}</button>
        </li>
      ))}
    </ol>
  );
});
