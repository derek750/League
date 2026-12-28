import type { Clip, HudState, Team } from "../api";
import { portrait, ultimate } from "../map/art";
import { seenAt, ultLeft } from "../playback";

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
        const left = ultLeft(who.ult_cooldowns ?? [], score.level, score.ult_at, second);
        const learned = score.ult_at != null || score.level >= 6;
        const ult = left ? `Ultimate back in ${left} s or less` : learned ? "Ultimate ready" : "Ultimate not learned yet";
        return (
          <button
            key={i} className={`player ${kind} ${isHidden ? "hidden" : ""}`} aria-pressed={!isHidden} onClick={() => onHide([String(i)], !isHidden)}
            title={`${who.name}: ${who.champion}, ${who.role}${STATUS[kind]}. ${ult}. Click to ${isHidden ? "show" : "hide"}.`}
          >
            <span className="portrait">
              <span className="face">
                {who.champion.slice(0, 2)}
                {art && <img src={portrait(who.champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
              </span>
              <span className="level">{score.level}</span>
            </span>
            <strong>{who.name}</strong>
            <span className="score">{score.kills}/{score.deaths}/{score.assists}</span>
            <span className={`ult ${left ? "waiting" : learned ? "" : "unused"}`}>
              R
              {art && <img src={ultimate(who.champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
              {left > 0 && <b>{left}</b>}
            </span>
          </button>
        );
      })}
    </section>
  );
}
