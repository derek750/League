import { memo, useState } from "react";
import type { Clip, HudState, TeamState } from "../api";
import { patchName, teamGold, thousands } from "../economy";
import { drake, icon } from "../map/art";
import { clock } from "../playback";

const DRAKES: Record<string, string> = {
  infernal: "#ff7a45", ocean: "#4fd1c5", mountain: "#c49a6c", cloud: "#cfe3ee", hextech: "#5aa9ff", chemtech: "#8bd450", elder: "#e8c66a",
};
// Counts shown only once a team has one: label, icon, and whether the icon comes in team colours.
const EXTRAS: [keyof TeamState, string, string, boolean][] = [
  ["grubs", "Grubs", "grubs", false], ["heralds", "Herald", "herald", true], ["atakhans", "Atakhan", "atakhan", false],
  ["barons", "Baron", "baron", true], ["inhibitors", "Inhibitors", "inhibitor", true],
];

/** The element's icon, or a coloured dot without the pictures. */
function Drake({ element, art }: { element: string; art: boolean }) {
  const [missing, setMissing] = useState(false);
  const name = `${element[0].toUpperCase()}${element.slice(1)} dragon`;
  if (!art || missing) return <i title={name} style={{ background: DRAKES[element] ?? "#c8aa6e" }} />;
  return <img src={drake(element)} alt={name} title={name} onError={() => setMissing(true)} />;
}

/** An icon and its number, or the number and its name without the pictures. */
function Stat({ picture, name, value, art }: { picture: string; name: string; value: number | string; art: boolean }) {
  const [missing, setMissing] = useState(false);
  const shown = art && !missing;
  return (
    <span title={name}>
      {shown && <img src={icon(picture)} alt={name} onError={() => setMissing(true)} />}
      <b>{value}</b>
      {!shown && ` ${name}`}
    </span>
  );
}

function Side({ info, state, team, art, gold }: { info: Clip["us"]; state: TeamState; team: "us" | "them"; art: boolean; gold: number | null }) {
  const colour = team === "us" ? 100 : 200;
  return (
    <div className={`side ${team}`}>
      <div className="summary">
        <strong className="who" title={`${info.name}, ${info.side} side`}>{info.name}</strong>
        <div className="taken">
          {gold !== null && <Stat picture="gold" name="Gold" value={thousands(gold)} art={art} />}
          <Stat picture={`tower-${colour}`} name="Towers" value={state.towers ?? 0} art={art} />
          {EXTRAS.map(([key, name, picture, coloured]) =>
            state[key] ? <Stat key={key} picture={coloured ? `${picture}-${colour}` : picture} name={name} value={state[key] as number} art={art} /> : null,
          )}
          <span className="drakes">
            {state.dragons?.map((d, i) => <Drake key={i} element={d} art={art} />)}
          </span>
        </div>
      </div>
      <div className="kills">{state.kills ?? 0}</div>
    </div>
  );
}

export const TopBar = memo(function TopBar({ clip, hud, second, art }: { clip: Clip; hud: HudState; second: number; art: boolean }) {
  return (
    <header className="topbar">
      <Side info={clip.us} state={hud.us} team="us" art={art} gold={teamGold(clip, "us", second)} />
      <div className="clock" title={`Game ${clip.game.game_number}${clip.game.patch ? `, patch ${patchName(clip.game.patch)}` : ""}`}>
        <time>{clock(second)}</time>
        {clip.us.series_wins + clip.them.series_wins > 0 && (
          <span className="series" title="Games won in this series">{clip.us.series_wins} – {clip.them.series_wins}</span>
        )}
      </div>
      <Side info={clip.them} state={hud.them} team="them" art={art} gold={teamGold(clip, "them", second)} />
    </header>
  );
});
