import { useCallback, useState } from "react";
import type { Clip, HudState, Team } from "../api";
import { bagAt, goldAt, slotsOf, statsAt, thousands } from "../economy";
import { item, portrait, ultimate } from "../map/art";
import { seenAt, ultLeft } from "../playback";
import { type Anchor, StatPanel } from "./StatPanel";

type Props = { clip: Clip; hud: HudState; second: number; team: Team; hidden: Set<string>; onHide: (slots: string[], hide: boolean) => void; art: boolean };

const STATUS = { here: "", dead: ", dead", lost: ", not seen" };

/** One square of the inventory, empty without a name. */
function Item({ name, count = 1, art, round = false }: { name?: string | null; count?: number; art: boolean; round?: boolean }) {
  return (
    <span className={`slot ${round ? "trinket" : ""}`} title={name ?? undefined}>
      {name && art && <img src={item(name)} alt={name} onError={(e) => (e.currentTarget.hidden = true)} />}
      {name && !art && name.slice(0, 1)}
      {count > 1 && <b>{count}</b>}
    </span>
  );
}

export function ClipTeam({ clip, hud, second, team, hidden, onHide, art }: Props) {
  const slots = clip.players.flatMap((p, i) => (p.team === team ? [i] : []));
  const allHidden = slots.every((i) => hidden.has(String(i)));
  const [open, setOpen] = useState<Anchor | null>(null);
  const close = useCallback(() => setOpen(null), []);
  const shown = open && statsAt(clip.players[open.slot]?.base, hud.players[open.slot].level, bagAt(clip.bags?.[open.slot], second), clip.items);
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
        const gold = goldAt(clip.purses?.[i], second);
        const items = bagAt(clip.bags?.[i], second);
        const bag = slotsOf(items, clip.items);
        const stats = statsAt(who.base, score.level, items, clip.items);
        return (
          <button
            key={i} className={`player ${kind} ${isHidden ? "hidden" : ""}`} aria-pressed={!isHidden} onClick={() => onHide([String(i)], !isHidden)}
            title={`${who.name}: ${who.champion}, ${who.role}${STATUS[kind]}. ${ult}. Click to ${isHidden ? "show" : "hide"}.${stats ? " Right-click for stats." : ""}`}
            onContextMenu={(e) => {
              if (!stats) return;
              e.preventDefault();
              const { left, right, top } = e.currentTarget.getBoundingClientRect();
              setOpen(open?.slot === i ? null : { slot: i, left, right, top });
            }}
          >
            <span className="portrait">
              <span className="face">
                {who.champion.slice(0, 2)}
                {art && <img src={portrait(who.champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
              </span>
              <span className="level">{score.level}</span>
            </span>
            <span className="line">
              <strong>{who.name}</strong>
              <span className="score">{score.kills}/{score.deaths}/{score.assists}</span>
            </span>
            <span className={`ult ${left ? "waiting" : learned ? "" : "unused"}`}>
              R
              {art && <img src={ultimate(who.champion)} alt="" onError={(e) => (e.currentTarget.hidden = true)} />}
              {left > 0 && <b>{left}</b>}
            </span>
            {gold && (
              <span className="purse">
                <b title="Gold not yet spent">{gold.money}</b>
                <small title="Gold earned">{thousands(gold.earned)}</small>
              </span>
            )}
            {(clip.bags?.length ?? 0) > 0 && (
              <span className="bag">
                {Array.from({ length: 6 }, (_, n) => <Item key={n} name={bag.slots[n]?.name} count={bag.slots[n]?.count} art={art} />)}
                <Item name={bag.trinket} art={art} round />
              </span>
            )}
          </button>
        );
      })}
      {open && shown && (
        <StatPanel
          anchor={open} team={team} champion={clip.players[open.slot].champion} name={clip.players[open.slot].name}
          level={hud.players[open.slot].level} stats={shown} patch={clip.stats_patch} art={art} onClose={close}
        />
      )}
    </section>
  );
}
