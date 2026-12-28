import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { Clip, Scene, Team } from "./api";
import { toggleCamp, type Cleared } from "./camps";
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

type Props = {
  clip: Clip; range: Range; layers: Layers; art: boolean; actions: (t: number) => ReactNode;
  /** The scene that found this moment, to draw over it. */
  compare: Scene | null;
  vision: Team | null;
  /** More switches for the playback bar. */
  controls: ReactNode;
};

export function ClipView({ clip, range, layers, art, compare, vision, controls, actions }: Props) {
  const [whole, setWhole] = useState(false);
  const part = whole || !range ? clip : range;
  const player = usePlayer(part.start, part.end);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [cleared, setCleared] = useState<Cleared>({});
  useKeys(player);

  // Camp timers belong to the game, so they stay across its moments and views of the same side.
  useEffect(() => setCleared({}), [clip.game.id, clip.view]);

  useEffect(() => {
    setWhole(false);
    setHidden(new Set());
    player.seek(range?.start ?? clip.start);
    // Only when another moment is opened, not every time the clock moves.
  }, [clip, range]);

  const hud = hudAt(clip.hud, player.t);
  const second = Math.floor(player.t);
  const picture = useMemo(
    () => clipPicture(clip, player.t, layers, hidden, compare, vision, cleared),
    [clip, player.t, layers, hidden, compare, vision, cleared],
  );
  const onTap = (at: Spot, reach: number) => {
    const camp = picture.camps.find((c) => Math.hypot(c.spot.u - at.u, c.spot.v - at.v) <= reach);
    if (camp) setCleared((old) => toggleCamp(clip, player.t, old, camp));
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
          <ClipTeam {...team} team="them" />
          {layers.objectives && <Timers clip={clip} second={second} />}
          {layers.feed && <Feed clip={clip} second={second} art={art} onSeek={player.seek} />}
        </aside>
      </div>
      <Timeline player={player} clip={clip} whole={whole} onWhole={range ? setWhole : undefined} controls={<>{actions(player.t)}{controls}</>} />
    </main>
  );
}
