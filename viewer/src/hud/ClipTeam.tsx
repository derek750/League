import type { Clip, HudState, Team } from "../api";
import { portrait } from "../map/art";
import { seenAt } from "../playback";

type Props = { clip: Clip; hud: HudState; second: number; team: Team; hidden: Set<string>; onHide: (slots: string[], hide: boolean) => void; art: boolean };

const STATUS = { here: "", dead: ", dead", lost: ", not seen" };

export function ClipTeam({ clip, hud, second, team, hidden, onHide, art }: Props) {
  const slots = clip.players.flatMap((p, i) => (p.team === team ? [i] : []));
  const allHidden = slots.every((i) => hidden.has(String(i)));
  return (
    <section className={`team ${team}`} aria-label={clip[team].name}>
      <h2>
        <button className="name" aria-pressed={!allHidden} title={allHidden ? "Show on the map" : "Hide from the map"} onClick={() => onHide(slots.map(String), !allHidden)}>
          {clip[team].name}
        </button>
      </h2>
      {slots.map((i) => {
        const [who, score] = [clip.players[i], hud.players[i]];
        const { kind } = seenAt(clip.tracks[i], second - clip.start, clip.walk);
        const isHidden = hidden.has(String(i));
        const ults = score.ultimates ? `, ${score.ultimates} ult${score.ultimates > 1 ? "s" : ""} used` : "";
        return (
          <button
            key={i} className={`player ${kind} ${isHidden ? "hidden" : ""}`} aria-pressed={!isHidden} onClick={() => onHide([String(i)], !isHidden)}
            title={`${who.name}: ${who.champion}, ${who.role}${STATUS[kind]}${ults}. Click to ${isHidden ? "show" : "hide"}.`}
          >
            <span className="face">
              {who.champion.slice(0, 2)}
              {art && <img src={portrait(who.champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
            </span>
            <strong>{who.name}</strong>
            <span className="score">{score.kills}/{score.deaths}/{score.assists}</span>
          </button>
        );
      })}
    </section>
  );
}
