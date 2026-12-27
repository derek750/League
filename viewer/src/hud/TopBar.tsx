import { memo } from "react";
import type { Clip, HudState, TeamState } from "../api";
import { clock } from "../playback";

const DRAKES: Record<string, string> = {
  infernal: "#ff7a45", ocean: "#4fd1c5", mountain: "#c49a6c", cloud: "#cfe3ee", hextech: "#5aa9ff", chemtech: "#8bd450", elder: "#e8c66a",
};
// Counts shown only once a team has one. Plates say little and Atakhan left the game in 2026.
const EXTRAS: [keyof TeamState, string][] = [["grubs", "Grubs"], ["heralds", "Herald"], ["atakhans", "Atakhan"], ["barons", "Baron"], ["inhibitors", "Inhibs"]];

function Side({ info, state, team }: { info: Clip["us"]; state: TeamState; team: "us" | "them" }) {
  return (
    <div className={`side ${team}`}>
      <div className="who">
        <strong>{info.name}</strong>
        <span className="sub">
          {info.side} side{info.series_wins > 0 && `, ${info.series_wins} won`}
        </span>
      </div>
      <div className="taken">
        <span title="Towers destroyed">
          <b>{state.towers ?? 0}</b> Towers
        </span>
        {EXTRAS.map(([key, name]) => (state[key] ? <span key={key}><b>{state[key] as number}</b> {name}</span> : null))}
        <span className="drakes">
          {state.dragons?.map((d, i) => <i key={i} title={`${d} dragon`} style={{ background: DRAKES[d] ?? "#c8aa6e" }} />)}
        </span>
      </div>
      <div className="kills">{state.kills ?? 0}</div>
    </div>
  );
}

export const TopBar = memo(function TopBar({ clip, hud, second }: { clip: Clip; hud: HudState; second: number }) {
  return (
    <header className="topbar">
      <Side info={clip.us} state={hud.us} team="us" />
      <div className="clock">
        <time>{clock(second)}</time>
        <span className="sub">
          Game {clip.game.game_number}
          {clip.game.patch && `, patch ${clip.game.patch}`}
        </span>
      </div>
      <Side info={clip.them} state={hud.them} team="them" />
    </header>
  );
});
