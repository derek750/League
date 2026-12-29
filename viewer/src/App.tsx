import { useCallback, useEffect, useState } from "react";
import { api, type Answer, type Building, type Clip, type Health, type Method, type Moment, type Scene, type SceneSummary, type Team, type View } from "./api";
import { AskBox } from "./AskBox";
import { ClipView, type Range } from "./ClipView";
import { GameList } from "./GameList";
import { amend, begin, commit, redo, undo } from "./history";
import { LayerMenu } from "./LayerMenu";
import { useLayers } from "./map/layers";
import { VisionToggle } from "./hud/VisionToggle";
import { AnswerList, MomentList } from "./MomentList";
import { copyClip, emptyScene, fromSaved } from "./scene";
import { SceneList } from "./SceneList";
import { SceneView } from "./SceneView";
import { SearchPanel } from "./SearchPanel";

const TABS = { games: "Games", scenes: "Scenes", results: "Results" };
const COPY_S = 30;
const ANYTHING: Method = "simple";

/** A search result, with the scene that found it, or null if a sentence did. */
type Found = { moment: Moment; scene: Scene | null };
type Results = { moments: Moment[]; scene: Scene } | { answer: Answer };
type Watching = { clip: Clip; range: Range; found: Found | null };
/** The scene as last saved or opened, to tell whether there is anything to lose. */
type Saved = { id: string | null; scene: Scene };

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [buildings, setBuildings] = useState<Building[]>([]);
  const [tab, setTab] = useState<keyof typeof TABS>("games");
  const [mode, setMode] = useState<"watch" | "practice">("watch");
  const [watching, setWatching] = useState<Watching | null>(null);
  const [history, setHistory] = useState(() => begin(emptyScene()));
  const [saved, setSaved] = useState<Saved>(() => ({ id: null, scene: history.now }));
  const [opened, setOpened] = useState(0); // counts scenes opened, so each starts with a fresh clock
  const [scenes, setScenes] = useState<SceneSummary[]>([]);
  const [results, setResults] = useState<Results | null>(null);
  const [method, setMethod] = useState<Method | null>(null);
  const [anyRole, setAnyRole] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [layers, toggleLayer] = useLayers();
  const [vision, setVision] = useState<Team | null>(null);
  const scene = history.now;
  const unsaved = scene !== saved.scene;
  const art = health?.art ?? false;

  const onProblem = useCallback((e: unknown) => setProblem(e instanceof Error ? e.message : String(e)), []);
  const listScenes = useCallback(() => api.scenes().then(setScenes, onProblem), [onProblem]);

  useEffect(() => {
    api.health().then(setHealth, onProblem);
    api.map().then(setBuildings, onProblem);
    listScenes();
  }, [onProblem, listScenes]);

  useEffect(() => {
    if (!unsaved) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  const watch = (id: string, view: View, range: Range, found: Found | null) =>
    api.game(id, view).then((clip) => {
      setWatching({ clip, range, found });
      setMode("watch");
    }, onProblem);

  const change = useCallback((next: Scene, again = false) => setHistory((h) => (again ? amend(h, next) : commit(h, next))), []);

  const edit = (next: Scene, id: string | null) => {
    if (unsaved && !window.confirm("This scene has changes that aren't saved. Leave them?")) return;
    setHistory(begin(next));
    setOpened((n) => n + 1);
    setSaved({ id, scene: next });
    setMode("practice");
  };

  const save = () =>
    api.saveScene(scene, saved.id).then((s) => {
      setSaved({ id: s.id, scene });
      listScenes();
    }, onProblem);

  const remove = (s: SceneSummary) => {
    if (!window.confirm(`Delete "${s.name}"?`)) return;
    api.deleteScene(s.id).then(() => {
      if (s.id === saved.id) setSaved({ id: null, scene: emptyScene() }); // still open, but no longer saved
      listScenes();
    }, onProblem);
  };

  const search = () => {
    const wanted = anyRole ? { ...scene, players: scene.players.map((p) => ({ ...p, role: null })) } : scene;
    setBusy(true);
    api.search(wanted, method ?? health?.methods[0] ?? ANYTHING)
      .then((moments) => {
        setResults({ moments, scene });
        setTab("results");
      }, onProblem)
      .finally(() => setBusy(false));
  };

  const ask = (text: string) => {
    setBusy(true);
    setProblem(null);
    api.ask(text)
      .then((answer) => {
        setResults({ answer });
        setTab("results");
      }, onProblem)
      .finally(() => setBusy(false));
  };

  return (
    <div className="app">
      <nav className="sidebar">
        <h1>Ghostline</h1>
        {health?.demo && <p className="notice">Made-up games, not real matches</p>}
        <AskBox busy={busy} onAsk={ask} />
        <div className="switch" role="group" aria-label="Mode">
          <button aria-pressed={mode === "watch"} onClick={() => setMode("watch")}>Watch</button>
          <button aria-pressed={mode === "practice"} onClick={() => setMode("practice")}>Practice</button>
        </div>
        <div className="tabs" role="tablist">
          {(Object.keys(TABS) as (keyof typeof TABS)[]).map((name) => (
            <button key={name} role="tab" aria-selected={tab === name} onClick={() => setTab(name)}>{TABS[name]}</button>
          ))}
        </div>
        {tab === "games" && <GameList openId={watching?.clip.game.id ?? null} onOpen={(id) => watch(id, 0, null, null)} onProblem={onProblem} />}
        {tab === "scenes" && (
          <SceneList
            scenes={scenes} openId={saved.id} onNew={() => edit(emptyScene(), null)} onDelete={remove}
            onOpen={(id) => api.scene(id).then((s) => edit(fromSaved(s), s.id), onProblem)}
          />
        )}
        {tab === "results" && results && "answer" in results && (
          <AnswerList
            answer={results.answer} open={watching?.found?.moment ?? null}
            onOpen={(moment) => watch(moment.game.id, moment.view, { start: moment.start, end: moment.end }, { moment, scene: null })}
          />
        )}
        {tab === "results" && !(results && "answer" in results) && (
          <MomentList
            moments={results?.moments ?? null} open={watching?.found?.moment ?? null}
            onOpen={(moment) => {
              // Windows are 30 s, but a longer scene was matched over its whole length.
              const end = Math.min(moment.game.duration_s, Math.max(moment.end, moment.start + Math.ceil(results!.scene.seconds)));
              watch(moment.game.id, moment.view, { start: moment.start, end }, { moment, scene: results!.scene });
            }}
          />
        )}
        <LayerMenu layers={layers} toggle={toggleLayer} art={art} />
      </nav>
      {mode === "practice" ? (
        <SceneView
          key={opened} scene={scene} buildings={buildings} layers={layers} art={art} vision={vision} controls={<VisionToggle vision={vision} onChange={setVision} />} change={change}
          canUndo={history.past.length > 0} canRedo={history.future.length > 0}
          onUndo={() => setHistory(undo)} onRedo={() => setHistory(redo)}
        >
          <div className="naming">
            <input aria-label="Scene name" value={scene.name} onChange={(e) => change({ ...scene, name: e.target.value })} />
            <button onClick={save} disabled={!unsaved && saved.id !== null}>{!unsaved && saved.id ? "Saved" : "Save"}</button>
          </div>
          {scene.origin && <p className="notice">Edited copy of a moment, not what happened</p>}
          <SearchPanel
            scene={scene} change={change} methods={health?.methods ?? []} method={method ?? health?.methods[0] ?? ANYTHING} setMethod={setMethod}
            anyRole={anyRole} setAnyRole={setAnyRole} busy={busy} onSearch={search}
          />
        </SceneView>
      ) : watching ? (
        <ClipView
          clip={watching.clip} range={watching.range} layers={layers} art={art} vision={vision} controls={<VisionToggle vision={vision} onChange={setVision} />} compare={watching.found?.moment.view === watching.clip.view ? watching.found.scene : null}
          actions={(t) => (
            <div className="actions">
              <button
                className="quiet"
                title={watching.range ? "Edit a copy of this moment in Practice" : `Edit a copy of the next ${COPY_S} s in Practice`}
                onClick={() => {
                  const [from, to] = watching.range ? [watching.range.start, watching.range.end] : [t, Math.min(t + COPY_S, watching.clip.end)];
                  edit(copyClip(watching.clip, from, to), null);
                }}
              >
                Edit a copy
              </button>
            </div>
          )}
        />
      ) : (
        <main className="stage blank"><p>Choose a game to watch, or build a scene in Practice.</p></main>
      )}
      {problem && <div className="problem" role="alert">{problem} <button onClick={() => setProblem(null)}>Close</button></div>}
    </div>
  );
}
