import { loadNavigation, navigationAt, navigationSeason, type NavigationPack } from "./map/navigation";
import { SearchFromHere } from "./SearchFromHere";
import { ReplayChat, useChatLog } from "./ReplayChat";
import { newPlan, project, revise, type Plan } from "./hypothetical";
import { Hypothetical } from "./HypotheticalView";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Building, Clip, Mark, Scene, Team } from "./api";
import { campAt, type CampControls } from "./camps";
import { Feed } from "./hud/Feed";
import { Timers } from "./hud/Timers";
import { Timeline } from "./hud/Timeline";
import { usePlayer } from "./hud/usePlayer";
import type { Layers } from "./map/layers";
import { MapView, type Gesture } from "./map/MapView";
import { scenePicture } from "./map/picture";
import { clock, type Spot } from "./playback";
import { addMark } from "./scene";
import { SceneTeam } from "./SceneTeam";
import { useKeys } from "./useKeys";

type Props = CampControls & {
  chatHost: HTMLElement | null; showChat: () => void;
  source: Clip | null; showDrawings: () => void;
  scene: Scene; buildings: Building[]; layers: Layers; art: boolean; vision: Team | null; controls: ReactNode;
  canUndo: boolean; canRedo: boolean; onUndo: () => void; onRedo: () => void;
  /** again means this continues the last change, so both are one undo step. */
  change: (scene: Scene, again?: boolean) => void;
};

export function SceneView({ chatHost, showChat, scene, source, showDrawings, cleared, onCamp, buildings, layers, art, vision, controls, change, canUndo, canRedo, onUndo, onRedo }: Props) {
  const conversation = useChatLog();
  const season = source ? navigationSeason(source.game.patch) : null;
  const [navigation, setNavigation] = useState<{ season: string; pack?: NavigationPack; problem?: string } | null>(null);
  useEffect(() => {
    if (season == null) return;
    let active = true;
    loadNavigation(season).then((pack) => {
      if (active) setNavigation({ season, pack });
    }, (e: unknown) => {
      if (active) setNavigation({ season, problem: e instanceof Error ? e.message : "Navigation grid could not be loaded." });
    });
    return () => { active = false; };
  }, [season]);
  const activeNavigation = navigation?.season === season ? navigation : null;
  const [opening, setOpening] = useState<{ text: string; plan: Plan } | null>(null);
  const [searchAt, setSearchAt] = useState<number | null>(null);
  const [frozen, setFrozen] = useState<number | null>(null);
  const player = usePlayer(0, scene.seconds);
  const [drawing, setDrawing] = useState(true);
  const stroke = useRef<{ before: Scene; points: Mark["points"] } | null>(null);

  useKeys(frozen === null && searchAt === null ? player : null, useCallback((e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      (e.shiftKey ? onRedo : onUndo)();
      return true;
    }
    return false;
  }, [onUndo, onRedo]));

  // Drawings and paths use elapsed seconds. Recorded events keep their original game clock.
  const start = scene.origin?.start ?? 0;
  const gameTime = start + player.t;
  const second = Math.floor(gameTime);
  const replay = source && gameTime <= source.end ? source : null;
  const picture = useMemo(
    () => scenePicture(scene, buildings, player.t, layers, vision, source, cleared),
    [scene, buildings, player.t, layers, vision, source, cleared],
  );
  const tapCamp = (spot: Spot, reach: number) => {
    const camp = campAt(picture.camps, spot, reach);
    if (camp && replay) onCamp(replay, gameTime, camp);
  };

  const onGesture = (g: Gesture) => {
    if (g.start) {
      if (player.playing) player.toggle();
      stroke.current = { before: scene, points: [[g.spot.u, g.spot.v]] };
      return;
    }
    const current = stroke.current;
    if (!current) return;
    if (g.end) stroke.current = null;
    const { points, before } = current;
    const [u, v] = points[points.length - 1];
    // A tap still reaches camps without leaving a stray dot.
    if (Math.hypot(g.spot.u - u, g.spot.v - v) < g.reach / 8) {
      if (g.end && points.length === 1) tapCamp(g.spot, g.reach);
      return;
    }
    points.push([g.spot.u, g.spot.v]);
    change(addMark(before, { kind: "ink", points: [...points], text: "", start: player.t, end: null }), points.length > 2);
  };

  if (searchAt !== null && source) {
    return <SearchFromHere key={source.game.id} source={source} at={searchAt} defaultView={scene.origin?.view ?? source.view} vision={vision} layers={layers} art={art}
      close={() => setSearchAt(null)} controls={controls} />;
  }
  if (frozen !== null && source) {
    return <Hypothetical host={chatHost} clip={source} navigation={activeNavigation?.pack}
      navigationProblem={activeNavigation?.problem} at={frozen} opening={opening} conversation={conversation} layers={layers} art={art} controls={controls}
      close={() => { setFrozen(null); setOpening(null); }} keep={(draft) => {
        change({ ...draft, name: scene.name + " · Hypothetical" });
        player.seek(0);
        setOpening(null);
        setFrozen(null);
      }} />;
  }
  const create = () => {
    if (player.playing) player.toggle();
    showChat();
    setFrozen(second);
  };
  return (
    <main className="stage">
      <header className="tools">
        {replay && <button className="main" onClick={() => { if (player.playing) player.toggle(); setSearchAt(second); }}>Search from here</button>}
        {replay && <button onClick={create}>Create hypothetical</button>}
        <button
          className="pen" aria-pressed={drawing && layers.marks}
          onClick={() => {
            setDrawing(!drawing || !layers.marks);
            showDrawings();
          }}
        >
          <span aria-hidden />Draw
        </button>
        <span className="gap" />
        <button onClick={onUndo} disabled={!canUndo} title="Ctrl or Cmd + Z">Undo</button>
        <button onClick={onRedo} disabled={!canRedo} title="Ctrl or Cmd + Shift + Z">Redo</button>
      </header>
      <div className="arena">
        <aside>
          <SceneTeam scene={scene} team="us" change={change} />
          <SceneTeam scene={scene} team="them" change={change} />
        </aside>
        <MapView picture={picture} art={art} panning={!drawing || !layers.marks} cursor="crosshair" onGesture={onGesture} onTap={tapCamp} />
        <aside>
          {source && <ReplayChat host={chatHost} clip={source} now={Math.min(second, source.end)} scene={{ from: start, to: start + scene.seconds }}
            log={conversation} pause={() => { if (player.playing) player.toggle(); }}
            seek={(time) => player.seek(time - start)}
            order={(text, intent, at) => {
              if (player.playing) player.toggle();
              const plan = revise(source, newPlan(), intent, null);
              project(source, at, plan, activeNavigation?.pack ? navigationAt(activeNavigation.pack, source, at).grid : null);
              setOpening({ text, plan });
              setFrozen(at);
            }} />}
          {replay && (layers.feed || layers.objectives) && (
            <section className="recording">
              <h2>Original replay <time>{clock(second)}</time></h2>
              {layers.objectives && <Timers clip={replay} second={second} />}
              {layers.feed && <Feed clip={replay} second={second} art={art} from={start} onSeek={(t) => player.seek(t - start)} />}
            </section>
          )}

        </aside>
      </div>
      <Timeline player={player} clip={source} offset={start} whole controls={controls} />
    </main>
  );
}
