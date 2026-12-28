import type { Clip } from "../api";
import { clock } from "../playback";
import { describe, IN_FEED } from "./Feed";
import { SPEEDS, type Player } from "./usePlayer";

type Props = { player: Player; clip: Clip | null; whole: boolean; onWhole?: (whole: boolean) => void };

export function Timeline({ player, clip, whole, onWhole }: Props) {
  const { t, from, to, playing, speed } = player;
  const share = (at: number) => `${(100 * (at - from)) / (to - from)}%`;
  return (
    <footer className="timeline">
      <button className="play" onClick={player.toggle} aria-label={playing ? "Pause" : "Play"} title="Space">{playing ? "❚❚" : "▶"}</button>
      <button className="quiet" onClick={() => player.step(-1)} title="Left arrow. Hold Shift for 10 s">−1s</button>
      <button className="quiet" onClick={() => player.step(1)} title="Right arrow. Hold Shift for 10 s">+1s</button>
      <div className="track">
        {clip?.events.filter((e) => IN_FEED(e) && e.kind !== "plate" && e.t >= from && e.t <= to).map((e, i) => (
          <button
            key={i} className={`event ${e.kind} ${e.team ?? ""}`} style={{ left: share(e.t) }} tabIndex={-1}
            title={`${clock(e.t)} ${describe(clip, e)}`} aria-label={`${clock(e.t)} ${describe(clip, e)}`} onClick={() => player.seek(Math.max(from, e.t - 5))}
          />
        ))}
        <input type="range" aria-label="Time" min={from} max={to} step={0.1} value={t} onChange={(e) => player.seek(Number(e.target.value))} />
      </div>
      <time>{clip ? clock(t) : `${t.toFixed(1)}s`} / {clip ? clock(to) : `${to}s`}</time>
      <select aria-label="Speed" value={speed} onChange={(e) => player.setSpeed(Number(e.target.value))}>
        {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
      </select>
      {onWhole && <button className="quiet" onClick={() => onWhole(!whole)}>{whole ? "Just the moment" : "Whole game"}</button>}
    </footer>
  );
}
