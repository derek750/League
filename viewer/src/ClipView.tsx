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
  detailedMap?: boolean;
  searchStyle?: boolean;
  splitFeed?: boolean; initialTime?: number; autoplay?: boolean; onPlayback?: (t: number, playing: boolean) => void;
  clip: Clip; range: Range; layers: Layers; art: boolean; active: boolean; onAnalyze: (t: number, range: Range) => void;
  /** The scene that found this moment, to draw over it. */
  compare: Scene | null;
  vision: Team | null;
  /** More switches for the playback bar. */
  controls: ReactNode;
};

export function ClipView({ searchStyle = false, detailedMap = false, splitFeed = false, initialTime, autoplay = false, onPlayback, clip, range, layers, art, compare, vision, controls, active, onAnalyze, cleared, onCamp }: Props) {
  const [whole, setWhole] = useState(false);
  const [feedSeek, setFeedSeek] = useState<number | null>(null);
  const part = whole || !range ? clip : range;
  const player = usePlayer(part.start, part.end);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  useKeys(active ? player : null);

  // Keep the replay clock and camp timers while a scene is open.
  useEffect(() => {
    if (!active && player.playing) player.toggle();
  }, [active, player]);

  useEffect(() => {
    setWhole(false);
    setHidden(new Set());
    if (autoplay) player.play(initialTime ?? range?.start ?? clip.start);
    else player.seek(initialTime ?? range?.start ?? clip.start);
    // Only when another moment is opened, not every time the clock moves.
  }, [clip, range]);

  useEffect(() => { onPlayback?.(player.t, player.playing); }, [player.t, player.playing, onPlayback]);

  useEffect(() => {
    if (feedSeek === null) return;
    player.seek(feedSeek);
    setFeedSeek(null);
  }, [feedSeek, whole]);
  const seekFeed = (t: number) => {
    if (t < part.start || t > part.end) { setWhole(true); setFeedSeek(t); }
    else player.seek(t);
  };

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
          {splitFeed && layers.feed && <Feed clip={clip} second={second} art={art} onSeek={seekFeed} />}
        </aside>
        <MapView picture={picture} art={art} detailedMap={detailedMap} searchStyle={searchStyle} panning={false} cursor="default" onTap={onTap} />
        <aside>
          <ClipTeam {...team} team="them" />
          {layers.objectives && <Timers clip={clip} second={second} />}
          {!splitFeed && layers.feed && <Feed clip={clip} second={second} art={art} onSeek={seekFeed} />}
        </aside>
      </div>
      <Timeline player={player} clip={clip} whole={whole} onWhole={range ? setWhole : undefined} controls={controls} onAnalyze={() => onAnalyze(player.t, whole ? null : range)} />
    </main>
  );
}
