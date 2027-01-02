import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type Building, type Clip, type Mark, type Moment, type Scene, type Team } from "./api";
import { Feed } from "./hud/Feed";
import { Timers } from "./hud/Timers";
import { Timeline } from "./hud/Timeline";
import { usePlayer } from "./hud/usePlayer";
import type { Layers } from "./map/layers";
import { MapView, type Gesture } from "./map/MapView";
import { clipPicture, scenePicture } from "./map/picture";
import { clock } from "./playback";
import { addMark, LONGEST_S, setSeconds } from "./scene";
import { SceneTeam } from "./SceneTeam";
import { I } from "./search/bits";
import { useKeys } from "./useKeys";

type Props = {
  comparison: Moment | null; onClose: () => void; onReplay: (moment: Moment) => void;
  layerMenu: ReactNode; searchPanel: ReactNode; panel: "plan" | "search" | "matches";
  onPlan: () => void; onSimilar: () => void;
  source: Clip | null; showDrawings: () => void;
  scene: Scene; buildings: Building[]; layers: Layers; art: boolean; vision: Team | null; controls: ReactNode;
  canUndo: boolean; canRedo: boolean; onUndo: () => void; onRedo: () => void;
  /** again means this continues the last change, so both are one undo step. */
  change: (scene: Scene, again?: boolean) => void;
};

const noHiddenPlayers = new Set<string>();

function MatchedMap({ clip, error, moment, elapsed, scene, layers, vision, art, linkedCamera, onReplay }: {
  clip: Clip | null; error: string; moment: Moment; elapsed: number; scene: Scene; layers: Layers; vision: Team | null; art: boolean;
  linkedCamera: React.ComponentProps<typeof MapView>["linkedCamera"]; onReplay: () => void;
}) {
  // Request the matched perspective so its player paths align with the scene.
  const t = Math.min(moment.start + elapsed, moment.game.duration_s);
  const picture = clip && clipPicture(clip, t, layers, noHiddenPlayers, { scene, start: moment.start }, vision);
  return <section className="board-slot">
    <h2><span>{moment.us} vs {moment.them}</span><time>{clock(t)}</time>
      <button className="quiet" onClick={onReplay} aria-label="Open matched replay" title="Open matched replay">{I.out}</button>
    </h2>
    {picture ? <MapView searchStyle detailedMap picture={picture} art={art} panning cursor="grab" linkedCamera={linkedCamera} />
      : <p role="status">{error || "Loading replay…"}</p>}
  </section>;
}

export function SceneView({ comparison, onClose, onReplay, layerMenu, searchPanel, panel, onPlan, onSimilar, scene, source, showDrawings, buildings, layers, art, vision, controls, change, canUndo, canRedo, onUndo, onRedo }: Props) {
  const [match, setMatch] = useState<{ moment: Moment; clip?: Clip; error?: string } | null>(null);
  useEffect(() => {
    if (!comparison) return;
    let live = true;
    api.game(comparison.game.id, comparison.view).then(
      (clip) => { if (live) setMatch({ moment: comparison, clip }); },
      (e) => { if (live) setMatch({ moment: comparison, error: String(e) }); },
    );
    return () => { live = false; };
  }, [comparison]);
  const loaded = comparison === match?.moment ? match : null;
  const player = usePlayer(0, scene.seconds);
  const [drawing, setDrawing] = useState(true);
  const matchPlayer = usePlayer(0, scene.seconds);
  const [independent, setIndependent] = useState<Moment | null>(null);
  const [matchActive, setMatchActive] = useState(false);
  const synced = !comparison || independent !== comparison;
  const selectMatch = !synced && matchActive;

  useEffect(() => {
    if (synced && matchPlayer.playing) matchPlayer.toggle();
    if (synced && independent) setIndependent(null);
  }, [synced, independent, matchPlayer]);

  const toggleSync = () => {
    if (synced) {
      matchPlayer.setSpeed(player.speed);
      if (player.playing) matchPlayer.play(player.t);
      else matchPlayer.seek(player.t);
      setMatchActive(false);
      setIndependent(comparison);
    } else {
      setIndependent(null);
    }
  };

  const stroke = useRef<{ before: Scene; points: Mark["points"] } | null>(null);

  useKeys(selectMatch ? matchPlayer : player, useCallback((e: KeyboardEvent) => {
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
    () => scenePicture(scene, buildings, player.t, layers, vision, source),
    [scene, buildings, player.t, layers, vision, source],
  );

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
    if (Math.hypot(g.spot.u - u, g.spot.v - v) < g.reach / 8) return;
    points.push([g.spot.u, g.spot.v]);
    change(addMark(before, { kind: "ink", points: [...points], text: "", start: player.t, end: null }), points.length > 2);
  };

  const camera = useState({ zoom: 1, x: 0, y: 0 });
  const [roster, setRoster] = useState(false);
  const [events, setEvents] = useState(false);
  const pen = drawing && layers.marks;
  const recording = replay && (layers.feed || layers.objectives) && <section className="recording">
    <h2>Original replay <time>{clock(second)}</time></h2>
    {layers.objectives && <Timers clip={replay} second={second} />}
    {layers.feed && <Feed clip={replay} second={second} art={art} from={start} onSeek={(t) => player.seek(t - start)} />}
  </section>;

  return (
    <main className={`editor ${comparison ? "comparing" : ""}`}>
      <aside className={`roster ${roster ? "shown" : ""}`}>
        <button className="roster-close quiet" onClick={() => setRoster(false)}>Close players {I.nope}</button>
        <SceneTeam scene={scene} team="us" change={change} />
        <SceneTeam scene={scene} team="them" change={change} />
      </aside>
      <div className="canvas-area">
        <div className="tools">
          <button aria-pressed={pen} onClick={() => { setDrawing(!pen); showDrawings(); }}>{I.pencil} Draw</button>
          <button aria-label="Pan" title="Pan" aria-pressed={!pen} onClick={() => setDrawing(false)}>{I.hand}</button>
          <button className="quiet" aria-label="Undo" onClick={onUndo} disabled={!canUndo} title="Undo (Ctrl or Cmd + Z)">{I.undo}</button>
          <button className="quiet" aria-label="Redo" onClick={onRedo} disabled={!canRedo} title="Redo (Ctrl or Cmd + Shift + Z)">{I.redo}</button>
          <button className="players-button" aria-expanded={roster} onClick={() => setRoster(!roster)}>{I.people} Players</button>
          <button popoverTarget="scene-notes" className="note-toggle">{I.notes} Notes{scene.notes && <i />}</button>
          <section id="scene-notes" className="drawer" popover="auto">
            <h2>Notes<button className="quiet" aria-label="Close notes" popoverTarget="scene-notes" popoverTargetAction="hide">{I.nope}</button></h2>
            <textarea aria-label="Notes" rows={9} placeholder="Add a note…" value={scene.notes} onChange={(e) => change({ ...scene, notes: e.target.value })} />
          </section>
          <span className="gap" />{layerMenu}
        </div>
        <div className="boards">
          <section className="board-slot">
            {comparison && <h2><span>My scene</span><time>{clock(second)}</time>
              <button className="quiet" onClick={onClose} title="Close comparison" aria-label="Close comparison">{I.full}</button>
            </h2>}
            <MapView searchStyle detailedMap picture={picture} art={art} panning={!pen} cursor="crosshair" onGesture={onGesture} linkedCamera={camera} />
          </section>
          {comparison && <MatchedMap clip={loaded?.clip ?? null} error={loaded?.error ?? ""} moment={comparison} elapsed={synced ? player.t : matchPlayer.t} scene={scene}
            layers={layers} vision={vision} art={art} linkedCamera={camera} onReplay={() => onReplay(comparison)} />}
        </div>
      </div>
      <aside className="inspector">
        <div className="tabs">
          <button aria-selected={panel === "plan"} onClick={onPlan}>Plan</button>
          <button aria-selected={panel !== "plan"} onClick={onSimilar}>Similar plays</button>
        </div>
        <div className="inspection">
          <label className="row">Duration<input type="number" min={1} max={LONGEST_S} value={scene.seconds}
            onChange={(e) => e.target.value && change(setSeconds(scene, Number(e.target.value)))} /> s</label>
          {panel === "plan" ? <>
            {recording}
            <button className="main find-similar" onClick={onSimilar}>{I.find} Find similar plays</button>
          </> : <>
            {recording && <button className="event-toggle" aria-expanded={events} onClick={() => setEvents(!events)}>Original replay　{clock(second)} {I.down}</button>}
            {events && recording}
            {searchPanel}
          </>}
        </div>
      </aside>
      <Timeline player={player} clip={source} offset={start} whole
        match={loaded?.clip && {
          clip: loaded.clip, start: loaded.moment.start, player: synced ? player : matchPlayer,
          synced, toggleSync, active: selectMatch, select: setMatchActive,
        }}
        controls={controls} />
    </main>
  );
}
