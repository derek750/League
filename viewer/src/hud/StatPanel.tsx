import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { patchName, type Stats } from "../economy";
import { icon, portrait } from "../map/art";

/** Where the card that was right-clicked sits. */
export type Anchor = { slot: number; left: number; right: number; top: number };

const WIDTH = 232;
const HEIGHT = 222;

// Two to a row, in the order of the game's own panel: icon, name, and how to write the number.
const ROWS: [keyof Stats, string, string, (value: number) => string][] = [
  ["ad", "ad", "Attack damage", (v) => `${Math.round(v)}`],
  ["ap", "ap", "Ability power", (v) => `${Math.round(v)}`],
  ["armor", "armor", "Armor", (v) => `${Math.round(v)}`],
  ["mr", "mr", "Magic resist", (v) => `${Math.round(v)}`],
  ["attackSpeed", "attack-speed", "Attack speed", (v) => v.toFixed(2)],
  ["haste", "haste", "Ability haste", (v) => `${Math.round(v)}`],
  ["moveSpeed", "move-speed", "Move speed", (v) => `${Math.round(v)}`],
  ["hp", "hp", "Health", (v) => `${Math.round(v)}`],
];

function Row({ picture, name, value, art }: { picture: string; name: string; value: string; art: boolean }) {
  const [missing, setMissing] = useState(false);
  const shown = art && !missing;
  return (
    <div title={name}>
      {shown ? <img src={icon(`stat-${picture}`)} alt={name} onError={() => setMissing(true)} /> : <dt>{name}</dt>}
      <dd>{value}</dd>
    </div>
  );
}

type Props = { anchor: Anchor; team: "us" | "them"; champion: string; name: string; level: number; stats: Stats; patch: string | null | undefined; art: boolean; onClose: () => void };

export function StatPanel({ anchor, team, champion, name, level, stats, patch, art, onClose }: Props) {
  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (!(e.target as Element).closest(".statpanel")) onClose();
    };
    const escape = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("pointerdown", away);
    window.addEventListener("keydown", escape);
    window.addEventListener("resize", onClose);
    return () => {
      window.removeEventListener("pointerdown", away);
      window.removeEventListener("keydown", escape);
      window.removeEventListener("resize", onClose);
    };
  }, [onClose]);

  const style = {
    width: WIDTH,
    left: team === "us" ? anchor.right + 10 : anchor.left - 10 - WIDTH,
    top: Math.max(8, Math.min(anchor.top, window.innerHeight - HEIGHT - 8)),
  };
  // Outside the side panel, which would otherwise hold it in.
  return createPortal(
    <div className={`statpanel ${team}`} role="dialog" aria-label={`${champion} stats`} style={style}>
      <header>
        <span className="face">
          {champion.slice(0, 2)}
          {art && <img src={portrait(champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
        </span>
        <span>
          <strong>{champion}</strong>
          <small>{name} · Level {level}</small>
        </span>
      </header>
      <dl>
        {ROWS.map(([key, picture, label, write]) => (
          <Row key={key} picture={picture} name={label} value={write(stats[key])} art={art} />
        ))}
      </dl>
      <footer title="From base stats, level and items. Runes, passives and buffs are not counted.">Estimated · {patch ? `stats patch ${patchName(patch)}` : "stats patch unknown"}</footer>
    </div>,
    document.body,
  );
}
