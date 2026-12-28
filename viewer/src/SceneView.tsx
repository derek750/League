import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import type { Building, Scene, Team } from "./api";
import { Timeline } from "./hud/Timeline";
import { usePlayer } from "./hud/usePlayer";
import type { Layers } from "./map/layers";
import { MapView, type Gesture } from "./map/MapView";
import { scenePicture } from "./map/picture";
import type { Spot } from "./playback";
import { addMark, LONGEST_S, setSeconds } from "./scene";
import { SceneTeam } from "./SceneTeam";
import { DRAWS, endOf, playerAt, TOOLS, use, type Stroke, type Tool } from "./tools";
import { useKeys } from "./useKeys";

type Props = {
  scene: Scene; buildings: Building[]; layers: Layers; art: boolean; vision: Team | null; controls: ReactNode; children: ReactNode;
  canUndo: boolean; canRedo: boolean; onUndo: () => void; onRedo: () => void;
  /** again means this continues the last change, so both are one undo step. */
  change: (scene: Scene, again?: boolean) => void;
};

export function SceneView({ scene, buildings, layers, art, vision, controls, children, change, canUndo, canRedo, onUndo, onRedo }: Props) {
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

  const picture = useMemo(() => scenePicture(scene, buildings, player.t, layers, vision), [scene, buildings, player.t, layers, vision]);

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
    if (g.end) stroke.current = null;
  };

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
        <MapView picture={picture} art={art} panning={tool === "pan"} cursor={tool === "move" ? "default" : "crosshair"} onGesture={onGesture} />
        <aside>
          {children}
          <label className="row">
            Length
            <input type="number" min={1} max={LONGEST_S} value={scene.seconds} onChange={(e) => e.target.value && change(setSeconds(scene, Number(e.target.value)))} /> s
          </label>
          <label className="notes">
            Notes
            <textarea rows={5} value={scene.notes} onChange={(e) => change({ ...scene, notes: e.target.value })} />
          </label>
        </aside>
      </div>
      <Timeline player={player} clip={null} whole controls={controls} />
    </main>
  );
}
