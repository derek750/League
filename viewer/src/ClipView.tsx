import { TradeView } from "./TradeView";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { Clip, Scene, Team } from "./api";
import { campAt, type CampControls } from "./camps";
import { ClipTeam } from "./hud/ClipTeam";
import { Feed } from "./hud/Feed";
import { Timeline } from "./hud/Timeline";
import { Timers } from "./hud/Timers";
import { TopBar } from "./hud/TopBar";
import { usePlayer } from "./hud/usePlayer";
import type { Layers } from "./map/layers";
import { MapView } from "./map/MapView";
import { clipPicture } from "./map/picture";
import { hudAt, type Spot } from "./playback";
import { useKeys } from "./useKeys";

/** The part of a game being watched, or null for all of it. */
export type Range = { start: number; end: number } | null;

type Props = CampControls & {
  clip: Clip; range: Range; layers: Layers; art: boolean; active: boolean; onAnalyze: (t: number, range: Range) => void;
  /** The scene that found this moment, to draw over it. */
  compare: Scene | null;
  vision: Team | null;
  /** More switches for the playback bar. */
  controls: ReactNode;
};

export function ClipView({ clip, range, layers, art, compare, vision, controls, active, onAnalyze, cleared, onCamp }: Props) {
  const [whole, setWhole] = useState(false);
  const part = whole || !range ? clip : range;
  const [tradeStart, setTradeStart] = useState<number | null>(null);
  const player = usePlayer(part.start, part.end);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  useKeys(active && tradeStart === null ? player : null);

  // Keep the replay clock and camp timers while a scene is open.
  useEffect(() => {
    if (!active && player.playing) player.toggle();
  }, [active, player]);

  useEffect(() => {
    setTradeStart(null);
    setWhole(false);
    setHidden(new Set());
    player.seek(range?.start ?? clip.start);
    // Only when another moment is opened, not every time the clock moves.
  }, [clip, range]);

  const hud = hudAt(clip.hud, player.t);
  const second = Math.floor(player.t);
  const picture = useMemo(
    () => {
      // The comparison starts at the matched moment even in whole-game playback.
      const overlay = compare && { scene: compare, start: range?.start ?? clip.start };
      return clipPicture(clip, player.t, layers, hidden, overlay, vision, cleared);
    },
    [clip, player.t, layers, hidden, compare, range, vision, cleared],
  );
  if (!active) return null;
  if (tradeStart !== null) return <TradeView key={clip.game.id} clip={clip} start={tradeStart} layers={layers} art={art} close={() => setTradeStart(null)} />;
  const onTap = (at: Spot, reach: number) => {
    const camp = campAt(picture.camps, at, reach);
    if (camp) onCamp(clip, player.t, camp);
  };
  const onHide = (slots: string[], hide: boolean) =>
    setHidden((old) => new Set(hide ? [...old, ...slots] : [...old].filter((s) => !slots.includes(s))));
  const team = { clip, hud, second, hidden, onHide, art };

  return (
    <main className="stage">
      {layers.hud && <TopBar clip={clip} hud={hud} second={second} art={art} />}
      <div className="arena">
        <aside>
          <ClipTeam {...team} team="us" />
        </aside>
        <MapView picture={picture} art={art} panning={false} cursor="default" onTap={onTap} />
        <aside>
          <button className="trade-open" onClick={() => {
            if (player.playing) player.toggle();
            setTradeStart(Math.floor(player.t));
          }}>Simulate trade</button>
          <ClipTeam {...team} team="them" />
          {layers.objectives && <Timers clip={clip} second={second} />}
          {layers.feed && <Feed clip={clip} second={second} art={art} onSeek={player.seek} />}
        </aside>
      </div>
      <Timeline player={player} clip={clip} whole={whole} onWhole={range ? setWhole : undefined} controls={controls} onAnalyze={() => onAnalyze(player.t, whole ? null : range)} />
    </main>
  );
}
