import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Answer, type Building, type Clip, type Health, type Method, type Moment, type Scene, type SceneSummary, type Team } from "./api";
import { AskBox } from "./AskBox";
import { toggleCamp, type CampControls, type Cleared } from "./camps";
import { ClipView, type Range } from "./ClipView";
import { GameList } from "./GameList";
import { amend, begin, commit, redo, undo } from "./history";
import { LayerMenu } from "./LayerMenu";
import { useLayers } from "./map/layers";
import { VisionToggle } from "./hud/VisionToggle";
import { AnswerList, MomentList } from "./MomentList";
import { clock } from "./playback";
import { Patch } from "./hud/Patch";
import { LONGEST_S, setSeconds, copyClip, otherSide, emptyScene, fromSaved } from "./scene";
import { SceneList } from "./SceneList";
import { SceneView } from "./SceneView";
import { SearchFromHere } from "./SearchFromHere";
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
  const [mode, setMode] = useState<"watch" | "analyze">("watch");
  const [searchHost, setSearchHost] = useState<HTMLDivElement | null>(null);
  const [panel, setPanel] = useState<"plan" | "search" | "matches">("plan");
  const [source, setSource] = useState<Clip | null>(null);
  const [clears, setClears] = useState<Record<string, Cleared>>({});
  const [watching, setWatching] = useState<Watching | null>(null);
  const [history, setHistory] = useState(() => begin(emptyScene()));
  const [saved, setSaved] = useState<Saved>(() => ({ id: null, scene: history.now }));
  const [opened, setOpened] = useState(0); // counts scenes opened, so each starts with a fresh clock
  const [scenes, setScenes] = useState<SceneSummary[]>([]);
  const [results, setResults] = useState<Results | null>(null);
  const [method, setMethod] = useState<Method | null>(null);
  const [anyRole, setAnyRole] = useState(false);
  const [otherGames, setOtherGames] = useState(true);
  const searchId = useRef(0);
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

  const watch = (id: string, range: Range, found: Found | null) =>
    api.game(id).then((clip) => {
      setWatching({ clip, range, found });
      setMode("watch");
    }, onProblem);

  // Saved scenes carry the start time and game id. Reuse the open replay when possible.
  const gameId = scene.origin?.game_id;
  useEffect(() => {
    if (!gameId || source?.game.id === gameId) return;
    let current = true;
    api.game(gameId).then((clip) => {
      if (current) setSource(clip);
    }, (e) => {
      if (current) onProblem(e);
    });
    return () => { current = false; };
  }, [gameId, source, onProblem]);

  const markCamp: CampControls["onCamp"] = (clip, t, camp) => {
    const id = clip.game.id;
    setClears((old) => ({ ...old, [id]: toggleCamp(clip, t, old[id] ?? {}, camp) }));
  };

  const change = useCallback((next: Scene, again = false) => setHistory((h) => (again ? amend(h, next) : commit(h, next))), []);

  const edit = (next: Scene, id: string | null) => {
    if (id && id === saved.id) return setMode("analyze");
    if (unsaved && !window.confirm("This scene has changes that aren't saved. Leave them?")) return;
    setSource(watching && watching.clip.game.id === next.origin?.game_id ? watching.clip : null);
    setHistory(begin(next));
    setOpened((n) => n + 1);
    setSaved({ id, scene: next });
    if (tab === "results") setTab("games");
    searchId.current++;
    setBusy(false);
    setResults(null);
    setPanel("plan");
    setMode("analyze");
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

  const search = async () => {
    const wanted = anyRole ? { ...scene, players: scene.players.map((p) => ({ ...p, role: null })) } : scene;
    const id = ++searchId.current;
    setBusy(true);
    setPanel("matches");
    setResults(null);
    try {
      const moments = await api.search(wanted, method ?? health?.methods[0] ?? ANYTHING, otherGames);
      if (id === searchId.current) setResults({ moments, scene });
    } catch (e) {
      if (id === searchId.current) {
        setPanel("search");
        onProblem(e);
      }
    } finally {
      if (id === searchId.current) setBusy(false);
    }
  };

  const ask = async (text: string) => {
    const id = ++searchId.current;
    setBusy(true);
    setProblem(null);
    try {
      const answer = await api.ask(text);
      if (id === searchId.current) {
        setResults({ answer });
        setTab("results");
      }
    } catch (e) {
      if (id === searchId.current) onProblem(e);
    } finally {
      if (id === searchId.current) setBusy(false);
    }
  };

  const controls = (
    <>
      {(mode === "watch" || scene.origin) && (
        <div className="tray">
          <button aria-pressed={layers.campTimers} disabled={!layers.camps} onClick={() => toggleLayer("campTimers")}>Jungle timers</button>
        </div>
      )}
      <VisionToggle vision={vision} onChange={setVision} />
    </>
  );

  const sceneResults = results && "scene" in results ? results : null;
  const matches = (
    <MomentList
      moments={sceneResults?.moments ?? null} open={watching?.found?.moment ?? null}
      onOpen={(moment) => {
        if (!sceneResults) return;
        // Windows are 30 s, but a longer scene was matched over its whole length.
        const end = Math.min(moment.game.duration_s, Math.max(moment.end, moment.start + Math.ceil(sceneResults.scene.seconds)));
        setTab("results");
        watch(moment.game.id, { start: moment.start, end }, { moment, scene: sceneResults.scene });
      }}
    />
  );

  return (
    <div className={`app ${mode}`}>
      <nav className="sidebar">
        <h1>Ghostline</h1>
        {health?.demo && <p className="notice">Made-up games, not real matches</p>}
        {mode === "analyze" ? (
          <>
            <button className="back" onClick={() => setMode("watch")}>← {watching ? "Back to replay" : "Back to games"}</button>
            <h2 className="analysis-title">{gameId ? "Search from here" : "Analyze"}</h2>
            {gameId ? (
              <>
                <div className="source"><time>{clock(scene.origin!.start)}</time>{source && <Patch clip={source} />}</div>
                <div className="search-host" ref={setSearchHost}>
                  {source?.game.id !== gameId && <p className="sub">Loading replay…</p>}
                </div>
              </>
            ) : (
              <>
                <div className="naming">
                  <input aria-label="Scene name" value={scene.name} onChange={(e) => change({ ...scene, name: e.target.value })} />
                  <button onClick={save} disabled={!unsaved && saved.id !== null}>{!unsaved && saved.id ? "Saved" : "Save"}</button>
                </div>
                <div className="switch" role="group" aria-label="Analysis tools">
                  <button aria-pressed={panel === "plan"} onClick={() => setPanel("plan")}>Macro plan</button>
                  <button aria-pressed={panel === "search" || panel === "matches"} onClick={() => setPanel(sceneResults || busy ? "matches" : "search")}>Search games</button>
                </div>
                {panel === "plan" ? (
                  <section className="plan">
                    <h2>Draw a rotation</h2>
                    <p>Draw in yellow to mark a rotation. Search uses champion paths only.</p>
                    <label className="row">
                      Duration
                      <input type="number" min={1} max={LONGEST_S} value={scene.seconds} onChange={(e) => e.target.value && change(setSeconds(scene, Number(e.target.value)))} /> s
                    </label>
                    <label className="notes">
                      Notes
                      <textarea rows={5} placeholder="What does the team gain or give up?" value={scene.notes} onChange={(e) => change({ ...scene, notes: e.target.value })} />
                    </label>
                  </section>
                ) : panel === "matches" ? (
                  <>
                    <div className="match-heading">
                      <h2>{busy ? "Searching…" : `${sceneResults?.moments.length ?? 0} matches`}</h2>
                      <button className="quiet" onClick={() => setPanel("search")}>Filters</button>
                    </div>
                    {sceneResults && <p className="sub">Open a replay to compare paths.</p>}
                    {sceneResults && matches}
                  </>
                ) : (
                  <>
                    <SearchPanel
                      scene={scene} change={change} methods={health?.methods ?? []} method={method ?? health?.methods[0] ?? ANYTHING} setMethod={setMethod}
                      otherGames={otherGames} setOtherGames={setOtherGames}
                      anyRole={anyRole} setAnyRole={setAnyRole} busy={busy} onSearch={search}
                    />
                    {sceneResults && <button onClick={() => setPanel("matches")}>Show last results</button>}
                  </>
                )}
              </>
            )}
          </>
        ) : (
          <>
            <AskBox busy={busy} onAsk={ask} />
            {opened > 0 && <button className="resume" onClick={() => setMode("analyze")}>Resume analysis <span className="sub">{scene.name}</span></button>}
            <div className="tabs" role="tablist">
              {(Object.keys(TABS) as (keyof typeof TABS)[]).map((name) => (
                <button key={name} role="tab" aria-selected={tab === name} onClick={() => setTab(name)}>{TABS[name]}</button>
              ))}
            </div>
            {tab === "games" && <GameList openId={watching?.clip.game.id ?? null} onOpen={(id) => watch(id, null, null)} onProblem={onProblem} />}
            {tab === "scenes" && (
              <SceneList
                scenes={scenes} openId={saved.id} onNew={() => edit(emptyScene(), null)} onDelete={remove}
                onOpen={(id) => api.scene(id).then((s) => edit(fromSaved(s), s.id), onProblem)}
              />
            )}
            {tab === "results" && (results && "answer" in results ? (
              <AnswerList
                answer={results.answer} open={watching?.found?.moment ?? null}
                onOpen={(moment) => watch(moment.game.id, { start: moment.start, end: moment.end }, { moment, scene: null })}
              />
            ) : matches)}
          </>
        )}
        <LayerMenu layers={layers} toggle={toggleLayer} art={art} />
      </nav>
      {mode === "analyze" ? (gameId ? (
        source?.game.id === gameId ? <SearchFromHere key={opened} source={source} at={scene.origin!.start}
          defaultView={scene.origin!.view} vision={vision} layers={layers} art={art} controls={controls}
          host={searchHost} close={() => setMode("watch")} /> : <main className="stage"><p>Loading replay…</p></main>
      ) : (
        <SceneView
          showDrawings={() => { if (!layers.marks) toggleLayer("marks"); }}
          key={opened} scene={scene} buildings={buildings} layers={layers} art={art} vision={vision} controls={controls} change={change}
          source={null} onCamp={markCamp}
          canUndo={history.past.length > 0} canRedo={history.future.length > 0}
          onUndo={() => setHistory(undo)} onRedo={() => setHistory(redo)}
        />
      )) : !watching && (
        <main className="stage blank">
          <h2>Watch a replay</h2>
          <p>Choose Analyze during playback to search from that moment and compare recorded decisions.</p>
          <button className="main" onClick={() => edit(emptyScene(), null)}>New analysis</button>
        </main>
      )}
      {watching && (
        <ClipView
          active={mode === "watch"}
          clip={watching.clip} range={watching.range} layers={layers} art={art} vision={vision} compare={watching.found?.scene ? (watching.found.moment.view ? otherSide(watching.found.scene) : watching.found.scene) : null}
          controls={controls} cleared={clears[watching.clip.game.id]} onCamp={markCamp}
          onAnalyze={(t, range) => {
            const from = Math.floor(Math.min(t, watching.clip.end - 1));
            const to = Math.min(range?.end ?? watching.clip.end, from + COPY_S);
            edit(copyClip(watching.clip, from, to), null);
          }}
        />
      )}
      {problem && <div className="problem" role="alert">{problem} <button onClick={() => setProblem(null)}>Close</button></div>}
    </div>
  );
}
