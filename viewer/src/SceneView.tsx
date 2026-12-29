import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import type { Building, Clip, Scene, Team } from "./api";
import { campAt, type CampControls } from "./camps";
import { Feed } from "./hud/Feed";
import { Timers } from "./hud/Timers";
import { Timeline } from "./hud/Timeline";
import { usePlayer } from "./hud/usePlayer";
import type { Layers } from "./map/layers";
import { MapView, type Gesture } from "./map/MapView";
import { scenePicture } from "./map/picture";
import { clock, type Spot } from "./playback";
import { addMark, holdPositions } from "./scene";
import { SceneTeam } from "./SceneTeam";
import { DRAWS, endOf, playerAt, TOOLS, use, type Stroke, type Tool } from "./tools";
import { useKeys } from "./useKeys";

type Props = CampControls & {
  source: Clip | null;
  scene: Scene; buildings: Building[]; layers: Layers; art: boolean; vision: Team | null; controls: ReactNode;
  canUndo: boolean; canRedo: boolean; onUndo: () => void; onRedo: () => void;
  /** again means this continues the last change, so both are one undo step. */
  change: (scene: Scene, again?: boolean) => void;
};

export function SceneView({ scene, source, cleared, onCamp, buildings, layers, art, vision, controls, change, canUndo, canRedo, onUndo, onRedo }: Props) {
  const player = usePlayer(0, scene.seconds);
  const [tool, setTool] = useState<Tool>("move");
  const [team, setTeam] = useState<Team>("us");
  const [stay, setStay] = useState<number | null>(null);
  const [writing, setWriting] = useState<Spot | null>(null);
  const stroke = useRef<(Stroke & { changed: boolean }) | null>(null);
  const shift = useRef(false);

  useKeys(player, useCallback((e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      (e.shiftKey ? onRedo : onUndo)();
      return true;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return false;
    const chosen = (Object.keys(TOOLS) as Tool[]).find((name) => TOOLS[name].key === e.key.toLowerCase());
    if (chosen) setTool(chosen);
    return chosen !== undefined;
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
    if (tool === "text") {
      if (g.end) setWriting(g.spot);
      return;
    }
    if (g.start) {
      if (player.playing) player.toggle();
      stroke.current = { player: playerAt(scene, player.t, g.spot, g.reach), line: [], before: scene, changed: false };
    }
    const now = stroke.current;
    if (!now) return;
    if (!g.end || !now.line.length) now.line.push(g.spot);
    const next = use(tool, now, g, { t: player.t, buildings: layers.buildings ? buildings : [], team, control: shift.current, stay, shown: layers });
    if (next !== now.before) {
      change(next, now.changed);
      now.changed = true;
    }
    if (g.end) {
      if (tool === "move" && !now.player && !now.changed && now.line.length === 1) tapCamp(g.spot, g.reach);
      stroke.current = null;
    }
  };

  const moving = scene.players.filter((p) => p.path.length > 1).length;

  return (
    <main className="stage" onPointerDownCapture={(e) => (shift.current = e.shiftKey)}>
      <header className="tools" role="toolbar" aria-label="Tools">
        {(Object.keys(TOOLS) as Tool[]).map((name) => (
          <button key={name} aria-pressed={tool === name} onClick={() => setTool(name)} title={`${TOOLS[name].help} (${TOOLS[name].key.toUpperCase()})`}>
            {TOOLS[name].name}
          </button>
        ))}
        <span className="gap" />
        <button onClick={onUndo} disabled={!canUndo} title="Ctrl or Cmd + Z">Undo</button>
        <button onClick={onRedo} disabled={!canRedo} title="Ctrl or Cmd + Shift + Z">Redo</button>
      </header>
      <div className="options">
        {DRAWS.includes(tool) && (
          <select aria-label="How long drawings stay" value={stay ?? ""} onChange={(e) => setStay(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Stays to the end</option>
            {[2, 5, 10].map((s) => <option key={s} value={s}>Stays {s} s</option>)}
          </select>
        )}
        {tool === "ward" && (
          <select aria-label="Ward team" value={team} onChange={(e) => setTeam(e.target.value as Team)}>
            <option value="us">Our ward</option>
            <option value="them">Their ward</option>
          </select>
        )}
      </div>
      {writing && (
        <form
          className="writing"
          onSubmit={(e) => {
            e.preventDefault();
            const text = String(new FormData(e.currentTarget).get("text")).trim();
            if (text) change(addMark(scene, { kind: "text", points: [[writing.u, writing.v]], text, start: player.t, end: endOf(player.t, stay) }));
            setWriting(null);
          }}
        >
          <input name="text" autoFocus placeholder="Text for the map" aria-label="Text for the map" maxLength={80} />
          <button className="main">Add</button>
          <button type="button" onClick={() => setWriting(null)}>Cancel</button>
        </form>
      )}
      <div className="arena">
        <aside>
          <SceneTeam scene={scene} team="us" change={change} />
          <SceneTeam scene={scene} team="them" change={change} />
        </aside>
        <MapView picture={picture} art={art} panning={tool === "pan"} cursor={tool === "move" ? "default" : "crosshair"} onGesture={onGesture} onTap={tapCamp} />
        <aside>
          {replay && (layers.feed || layers.objectives) && (
            <section className="recording">
              <h2>Original replay <time>{clock(second)}</time></h2>
              {layers.objectives && <Timers clip={replay} second={second} />}
              {layers.feed && <Feed clip={replay} second={second} art={art} from={start} onSeek={(t) => player.seek(t - start)} />}
            </section>
          )}

          <section className="inspector">
            <h2>{TOOLS[tool].name} <kbd>{TOOLS[tool].key.toUpperCase()}</kbd></h2>
            <p>{TOOLS[tool].help}</p>
          </section>
          <section className="inspector">
            <h2>Player paths</h2>
            <p>{moving} moving · {scene.seconds} s</p>
            <button disabled={!moving} onClick={() => {
              if (player.playing) player.toggle();
              player.seek(0);
              change(holdPositions(scene));
              setTool("path");
            }}>Clear movement</button>
            <p className="sub">Keep each player's first known position and draw new routes.</p>
          </section>
        </aside>
      </div>
      <Timeline player={player} clip={source} offset={start} whole controls={controls} />
    </main>
  );
}
