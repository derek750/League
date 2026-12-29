import { memo, useState } from "react";
import type { Clip, HudState, TeamState } from "../api";
import { teamGold, thousands } from "../economy";
import { drake } from "../map/art";
import { clock } from "../playback";

const DRAKES: Record<string, string> = {
  infernal: "#ff7a45", ocean: "#4fd1c5", mountain: "#c49a6c", cloud: "#cfe3ee", hextech: "#5aa9ff", chemtech: "#8bd450", elder: "#e8c66a",
};
// Counts shown only once a team has one. Plates say little and Atakhan left the game in 2026.
const EXTRAS: [keyof TeamState, string][] = [["grubs", "Grubs"], ["heralds", "Herald"], ["atakhans", "Atakhan"], ["barons", "Baron"], ["inhibitors", "Inhibs"]];

/** The element's icon, or a coloured dot without the pictures. */
function Drake({ element, art }: { element: string; art: boolean }) {
  const [missing, setMissing] = useState(false);
  const name = `${element[0].toUpperCase()}${element.slice(1)} dragon`;
  if (!art || missing) return <i title={name} style={{ background: DRAKES[element] ?? "#c8aa6e" }} />;
  return <img src={drake(element)} alt={name} title={name} onError={() => setMissing(true)} />;
}

function Side({ info, state, team, art, gold }: { info: Clip["us"]; state: TeamState; team: "us" | "them"; art: boolean; gold: number | null }) {
  return (
    <div className={`side ${team}`}>
      <div className="who" title={`${info.side} side`}>
        <strong>{info.name}</strong>
      </div>
      <div className="taken">
        {gold !== null && (
          <span title="Gold earned">
            <b>{thousands(gold)}</b> Gold
          </span>
        )}
        <span title="Towers destroyed">
          <b>{state.towers ?? 0}</b> Towers
        </span>
        {EXTRAS.map(([key, name]) => (state[key] ? <span key={key}><b>{state[key] as number}</b> {name}</span> : null))}
        <span className="drakes">
          {state.dragons?.map((d, i) => <Drake key={i} element={d} art={art} />)}
        </span>
      </div>
      <div className="kills">{state.kills ?? 0}</div>
    </div>
  );
}

export const TopBar = memo(function TopBar({ clip, hud, second, art }: { clip: Clip; hud: HudState; second: number; art: boolean }) {
  return (
    <header className="topbar">
      <Side info={clip.us} state={hud.us} team="us" art={art} gold={teamGold(clip, "us", second)} />
      <div className="clock" title={`Game ${clip.game.game_number}${clip.game.patch ? `, patch ${clip.game.patch}` : ""}`}>
        <time>{clock(second)}</time>
        {clip.us.series_wins + clip.them.series_wins > 0 && (
          <span className="series" title="Games won in this series">{clip.us.series_wins} – {clip.them.series_wins}</span>
        )}
      </div>
      <Side info={clip.them} state={hud.them} team="them" art={art} gold={teamGold(clip, "them", second)} />
    </header>
  );
});
