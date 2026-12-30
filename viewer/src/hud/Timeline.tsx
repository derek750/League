import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import type { Clip } from "../api";
import { clock, jumpTo, recordingGaps } from "../playback";
import { describe, IN_FEED } from "./Feed";
import { SPEEDS, type Player } from "./usePlayer";

const SHAPES = {
  play: "M6 4.5v11l9-5.5z", pause: "M6 4.5h3v11H6zM11 4.5h3v11h-3z", back: "M5 5h2v10H5zM15 5v10l-7-5z", next: "M13 5h2v10h-2zM5 5v10l7-5z",
};
const Icon = ({ shape }: { shape: keyof typeof SHAPES }) => <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden><path d={SHAPES[shape]} fill="currentColor" /></svg>;

type Props = { player: Player; clip: Clip | null; offset?: number; whole: boolean; onWhole?: (whole: boolean) => void; onAnalyze?: () => void; controls?: ReactNode };

export function Timeline({ player, clip, offset, whole, onWhole, onAnalyze, controls }: Props) {
  const { t, from, to, playing, speed } = player;
  const percent = (seconds: number) => `${(100 * seconds) / (to - from || 1)}%`;
  const share = (at: number) => percent(at - from);
  const replay = clip && offset === undefined;
  const start = offset ?? 0;
  const [hover, setHover] = useState<number | null>(null);
  const gaps = useMemo(() => {
    if (!clip) return [];
    // Restrict the stripe to the selected window, but label the full cut.
    return recordingGaps(clip).filter((g) => g.end > start + from && g.start < start + to);
  }, [clip, start, from, to]);
  const gapAt = (time: number) => gaps.find((g) => g.start <= time && time < g.end);
  const current = gapAt(start + t);
  const cut = (hover === null ? null : gapAt(start + hover)) ?? current;
  const events = clip?.events.filter((e) => IN_FEED(e) && e.kind !== "plate" && e.t >= start + from && e.t <= start + to) ?? [];
  const jump = (direction: 1 | -1) => {
    const at = jumpTo(events.map((e) => e.t - start), t, direction);
    player.seek(at ?? (direction > 0 ? to : from));
  };
  return (
    <footer className="timeline">
      <button className="play" onClick={player.toggle} aria-label={playing ? "Pause" : "Play"} title="Space"><Icon shape={playing ? "pause" : "play"} /></button>
      {replay ? (
        <>
          <button className="quiet" onClick={() => jump(-1)} aria-label="Previous event" title="Previous event"><Icon shape="back" /></button>
          <button className="quiet" onClick={() => jump(1)} aria-label="Next event" title="Next event"><Icon shape="next" /></button>
        </>
      ) : (
        <>
          <button className="quiet" onClick={() => player.step(-1)} title="Left arrow. Hold Shift for 10 s">−1s</button>
          <button className="quiet" onClick={() => player.step(1)} title="Right arrow. Hold Shift for 10 s">+1s</button>
        </>
      )}
      <div className="track">
        {events.map((e, i) => (
          <button
            key={i} className={`event ${e.kind} ${e.team ?? ""}`} style={{ left: share(e.t - start) }} tabIndex={-1}
            title={`${clock(e.t)} ${describe(clip!, e)}`} aria-label={`${clock(e.t)} ${describe(clip!, e)}`} onClick={() => player.seek(Math.max(from, e.t - start - 5))}
          />
        ))}
        <div className="rail" aria-hidden="true" style={{ "--done": share(t) } as CSSProperties}>
          {gaps.map((g) => {
            const left = Math.max(from, g.start - start);
            const right = Math.min(to, g.end - start);
            return <span key={g.start} className="data-gap" style={{ left: share(left), width: percent(right - left) }} />;
          })}
          {cut && (
            <span className="gap-label" style={{ left: `clamp(62px, ${share((cut.start + cut.end) / 2 - start)}, 100% - 62px)` }}>
              No data · {cut.end - cut.start}s
            </span>
          )}
        </div>
        <input
          type="range" aria-label="Time" min={from} max={to} step={0.1} value={t}
          aria-valuetext={current ? `${clock(start + t)}, no data for ${current.end - current.start} seconds` : undefined}
          onChange={(e) => player.seek(Number(e.target.value))}
          onPointerMove={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            const fraction = (e.clientX - box.left - 6) / (box.width - 12);
            setHover(from + Math.max(0, Math.min(1, fraction)) * (to - from));
          }}
          onPointerLeave={() => setHover(null)}
        />
      </div>
      <time>{replay ? clock(t) : `${t.toFixed(1)}s`} <span>/ {replay ? clock(to) : `${to}s`}</span></time>
      {controls}
      <div className="tray" role="group" aria-label="Speed">
        {SPEEDS.map((s) => <button key={s} aria-pressed={speed === s} onClick={() => player.setSpeed(s)}>{s}×</button>)}
      </div>
      {onWhole && <button className="quiet" onClick={() => onWhole(!whole)}>{whole ? "Just the moment" : "Whole game"}</button>}
      {onAnalyze && (
        <button className="main analyze" onClick={onAnalyze} title={onWhole && !whole ? "Analyze this match window" : "Edit paths or search other games from this time"}>
          <svg aria-hidden width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
            <circle cx="8" cy="8" r="6" /><path d="m13 13 5 5M5 9l2-2 2 2 2-3" />
          </svg>
          Analyze
        </button>
      )}
    </footer>
  );
}
