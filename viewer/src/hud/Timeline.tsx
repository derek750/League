import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import type { Clip } from "../api";
import { clock, jumpTo, timelineGaps } from "../playback";
import { describe, IN_FEED } from "./Feed";
import { SPEEDS, type Player } from "./usePlayer";

const SHAPES = {
  play: "M6 4.5v11l9-5.5z", pause: "M6 4.5h3v11H6zM11 4.5h3v11h-3z", back: "M5 5h2v10H5zM15 5v10l-7-5z", next: "M13 5h2v10h-2zM5 5v10l7-5z",
};
const Icon = ({ shape }: { shape: keyof typeof SHAPES }) => <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden><path d={SHAPES[shape]} fill="currentColor" /></svg>;

type Comparison = {
  clip: Clip; start: number; player: Player;
  synced: boolean; toggleSync: () => void;
  active: boolean; select: (match: boolean) => void;
};

type Props = { player: Player; clip: Clip | null; offset?: number; match?: Comparison; whole: boolean; onWhole?: (whole: boolean) => void; onAnalyze?: () => void; controls?: ReactNode };

function eventsIn(clip: Clip | null, start: number, from: number, to: number) {
  return clip?.events.filter((e) => IN_FEED(e) && e.kind !== "plate" && e.t >= start + from && e.t <= start + to) ?? [];
}

function Track({ player, clip, start, events, label, caption, select, selected }: {
  player: Player; clip: Clip | null; start: number; events: ReturnType<typeof eventsIn>; label: string; caption?: string; select?: () => void; selected?: boolean;
}) {
  const { t, from, to } = player;
  const percent = (seconds: number) => `${(100 * seconds) / (to - from || 1)}%`;
  const share = (at: number) => percent(at - from);
  const [hover, setHover] = useState<number | null>(null);
  const gaps = useMemo(() => clip ? timelineGaps(clip, start + from, start + to) : [], [clip, start, from, to]);
  const gapAt = (time: number) => gaps.find((g) => g.left <= time && time < g.right);
  const current = gapAt(start + t);
  const cut = (hover === null ? null : gapAt(start + hover)) ?? current;
  return (
    <div className="track" onFocus={select} onPointerDown={select}>
      {caption && (select ? (
        <button className="track-caption" data-active={selected} onClick={() => { select(); player.toggle(); }}
          aria-label={`${player.playing ? "Pause" : "Play"} ${caption.toLowerCase()}`}>
          <Icon shape={player.playing ? "pause" : "play"} />{caption}
        </button>
      ) : <span className="track-caption">{caption}</span>)}
      {events.map((e, i) => (
        <button
          key={i} className={`event ${e.kind} ${e.team ?? ""}`} style={{ left: share(e.t - start) }} tabIndex={-1}
          title={`${clock(e.t)} ${describe(clip!, e)}`} aria-label={`${clock(e.t)} ${describe(clip!, e)}`} onClick={() => player.seek(Math.max(from, e.t - start - 5))}
        />
      ))}
      <div className="rail" aria-hidden="true" style={{ "--done": share(t) } as CSSProperties}>
        {gaps.map((g) => (
          <span key={g.left} className="data-gap" style={{ left: share(g.left - start), width: percent(g.right - g.left) }} />
        ))}
        {cut && (
          <span className="gap-label" style={{ left: `clamp(62px, ${share((cut.left + cut.right) / 2 - start)}, 100% - 62px)` }}>
            No data · {cut.duration}s
          </span>
        )}
      </div>
      <input
        type="range" aria-label={label} min={from} max={to} step={0.1} value={t}
        aria-valuetext={current ? `${clock(start + t)}, no data for ${current.duration} seconds` : undefined}
        onChange={(e) => player.seek(Number(e.target.value))}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const fraction = (e.clientX - box.left - 6) / (box.width - 12);
          setHover(from + Math.max(0, Math.min(1, fraction)) * (to - from));
        }}
        onPointerLeave={() => setHover(null)}
      />
    </div>
  );
}

export function Timeline({ player: scenePlayer, clip, offset, match, whole, onWhole, onAnalyze, controls }: Props) {
  const player = match?.active ? match.player : scenePlayer;
  const { t, from, to, playing, speed } = player;
  const replay = clip && offset === undefined;
  const start = offset ?? 0;
  const events = eventsIn(clip, start, from, to);
  const matched = match ? eventsIn(match.clip, match.start, from, to) : [];
  const jump = (direction: 1 | -1) => {
    const times = match?.active ? [] : events.map((e) => e.t - start);
    if (match && (match.synced || match.active)) times.push(...matched.map((e) => e.t - match.start));
    const at = jumpTo(times.sort((a, b) => a - b), t, direction);
    player.seek(at ?? (direction > 0 ? to : from));
  };
  return (
    <footer className="timeline">
      {match && (
        <button className="sync-toggle" aria-pressed={match.synced} onClick={match.toggleSync}
          title={match.synced ? "Control each timeline separately" : "Align match playback to the scene"}>
          {match.synced ? "Synced" : "Unsynced"}
        </button>
      )}
      <button className="play" onClick={player.toggle} aria-label={playing ? "Pause" : "Play"} title="Space"><Icon shape={playing ? "pause" : "play"} /></button>
      {(clip || match) && (
        <>
          <button className="quiet" onClick={() => jump(-1)} aria-label="Previous event" title="Previous event"><Icon shape="back" /></button>
          <button className="quiet" onClick={() => jump(1)} aria-label="Next event" title="Next event"><Icon shape="next" /></button>
        </>
      )}
      {!replay && (
        <>
          <button className="quiet" onClick={() => player.step(-1)} title="Left arrow. Hold Shift for 10 s">−1s</button>
          <button className="quiet" onClick={() => player.step(1)} title="Right arrow. Hold Shift for 10 s">+1s</button>
        </>
      )}
      <Track player={scenePlayer} clip={clip} start={start} events={events} label="Time" caption={match && "Scene"}
        select={match && !match.synced ? () => match.select(false) : undefined} selected={!match?.active} />
      {match && <Track player={match.player} clip={match.clip} start={match.start} events={matched} label="Match time" caption="Match"
        select={!match.synced ? () => match.select(true) : undefined} selected={match.active} />}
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
