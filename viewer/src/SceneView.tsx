import { Hypothetical } from "./HypotheticalView";
import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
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
  source: Clip | null; showDrawings: () => void;
  scene: Scene; buildings: Building[]; layers: Layers; art: boolean; vision: Team | null; controls: ReactNode;
  canUndo: boolean; canRedo: boolean; onUndo: () => void; onRedo: () => void;
  /** again means this continues the last change, so both are one undo step. */
  change: (scene: Scene, again?: boolean) => void;
};

export function SceneView({ scene, source, showDrawings, cleared, onCamp, buildings, layers, art, vision, controls, change, canUndo, canRedo, onUndo, onRedo }: Props) {
  const [question, setQuestion] = useState("");
  const [frozen, setFrozen] = useState<number | null>(null);
  const player = usePlayer(0, scene.seconds);
  const [drawing, setDrawing] = useState(true);
  const stroke = useRef<{ before: Scene; points: Mark["points"] } | null>(null);

  useKeys(frozen === null ? player : null, useCallback((e: KeyboardEvent) => {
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

  if (frozen !== null && source) {
    return <Hypothetical clip={source} at={frozen} initial={question} layers={layers} art={art} controls={controls}
      close={() => { setFrozen(null); setQuestion(""); }} keep={(draft) => {
        change({ ...draft, name: scene.name + " · Hypothetical" });
        player.seek(0);
        setQuestion("");
        setFrozen(null);
      }} />;
  }
  const create = () => {
    if (player.playing) player.toggle();
    setFrozen(second);
  };
  return (
    <main className="stage">
      <header className="tools">
        {replay && <button className="main" onClick={create}>Create hypothetical</button>}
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
          {replay && <form className="scenario-start" onSubmit={(e) => { e.preventDefault(); create(); }}>
            <h2>Scenario chat · {clock(second)}</h2>
            <textarea aria-label="Ask what if" rows={3} placeholder="What if our jungler goes mid instead?"
              value={question} onChange={(e) => setQuestion(e.target.value)}
              onFocus={() => { if (player.playing) player.toggle(); }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  create();
                }
              }} />
            <button disabled={!question.trim()}>Create from message</button>
            <small>Only your message goes to OpenRouter.</small>
          </form>}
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
