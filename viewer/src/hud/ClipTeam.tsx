import type { Clip, HudState, Team } from "../api";
import { portrait } from "../map/art";
import { seenAt } from "../playback";

type Props = { clip: Clip; hud: HudState; second: number; team: Team; hidden: Set<string>; onHide: (slots: string[], hide: boolean) => void; art: boolean };

const STATUS = { here: "", dead: "Dead", lost: "Not seen" };

export function ClipTeam({ clip, hud, second, team, hidden, onHide, art }: Props) {
  const slots = clip.players.flatMap((p, i) => (p.team === team ? [i] : []));
  const allHidden = slots.every((i) => hidden.has(String(i)));
  return (
    <section className={`team ${team}`} aria-label={clip[team].name}>
      <h2>
        {clip[team].name}
        <button className="quiet" onClick={() => onHide(slots.map(String), !allHidden)}>{allHidden ? "Show" : "Hide"}</button>
      </h2>
      {slots.map((i) => {
        const [who, score] = [clip.players[i], hud.players[i]];
        const { kind } = seenAt(clip.tracks[i], second - clip.start, clip.walk);
        const isHidden = hidden.has(String(i));
        return (
          <div key={i} className={`player ${kind} ${isHidden ? "hidden" : ""}`}>
            <span className="face">
              {who.champion.slice(0, 2)}
              {art && <img src={portrait(who.champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
            </span>
            <span className="about">
              <strong>{who.name}</strong>
              <span className="sub">{who.champion}, {who.role}</span>
            </span>
            <span className="score">
              {score.kills}/{score.deaths}/{score.assists}
              <span className="sub">{STATUS[kind] || (score.ultimates ? `${score.ultimates} ult${score.ultimates > 1 ? "s" : ""}` : "")}</span>
            </span>
            <button className="quiet" onClick={() => onHide([String(i)], !isHidden)} aria-label={`${isHidden ? "Show" : "Hide"} ${who.name}`}>
              {isHidden ? "Show" : "Hide"}
            </button>
          </div>
        );
      })}
    </section>
  );
}
