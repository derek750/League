import "@fontsource-variable/geist";
import "./style.css";
import "./studio.css";
import { I } from "./search/bits";
import { Activity, useEffectEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, type Building, type Clip, type Health, type Method, type Moment, type Scene, type SceneSummary, type Team } from "./api";
import { ReplayFrame } from "./search/ReplayViewer";
import { ClipView, type Range } from "./ClipView";
import { amend, begin, commit, redo, undo } from "./history";
import { LayerMenu } from "./LayerMenu";
import { useLayers } from "./map/layers";
import { VisionToggle } from "./hud/VisionToggle";
import { MomentList } from "./MomentList";

import { Patch } from "./hud/Patch";
import { copyClip, otherSide, emptyScene, fromSaved } from "./scene";
import { SceneList } from "./SceneList";
import { SceneView } from "./SceneView";
import { SearchPanel } from "./SearchPanel";

const COPY_S = 30;
const ANYTHING: Method = "simple";

type Results = { moments: Moment[]; scene: Scene };
type Watching = { clip: Clip; range: Range; compare: Scene | null };
/** The scene as last saved or opened, to tell whether there is anything to lose. */
type Saved = { id: string | null; scene: Scene };

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [buildings, setBuildings] = useState<Building[]>([]);
  const [mode, setMode] = useState<"watch" | "analyze">(location.hash.includes("game=") ? "watch" : "analyze");
  const [comparison, setComparison] = useState<Moment | null>(null);
  const [panel, setPanel] = useState<"plan" | "search" | "matches">("plan");
  const [source, setSource] = useState<Clip | null>(null);
  const [watching, setWatching] = useState<Watching | null>(null);
  const [history, setHistory] = useState(() => begin(emptyScene()));
  const [saved, setSaved] = useState<Saved>(() => ({ id: null, scene: history.now }));
  const [opened, setOpened] = useState(0); // counts scenes opened, so each starts with a fresh clock
  const pendingSave = useRef<symbol | null>(null);
  const [saving, setSaving] = useState(false);
  const [scenes, setScenes] = useState<SceneSummary[]>([]);
  const [sceneResults, setResults] = useState<Results | null>(null);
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

  const openLink = useEffectEvent((clip: Clip, range: Range, analyze: boolean) => {
    if (analyze) edit(copyClip(clip, range?.start ?? 0, range?.end ?? Math.min(COPY_S, clip.end)), null, clip);
    else {
      setWatching({ clip, range, compare: null });
      setMode("watch");
    }
  });

  useEffect(() => {
    let request = 0;
    const show = () => {
      const token = ++request;
      const params = new URLSearchParams(location.hash.slice(1));
      const id = params.get("game");
      if (!id) return;
      api.game(id).then((clip) => {
        if (token !== request) return;
        const start = Math.max(clip.start, Number(params.get("from")));
        const end = Math.min(clip.end, Number(params.get("to")));
        openLink(clip, start < end ? { start, end } : null, params.get("analyze") === "1");
      }, (e) => { if (token === request) onProblem(e); });
    };
    show();
    window.addEventListener("hashchange", show);
    return () => { request++; window.removeEventListener("hashchange", show); };
  }, [onProblem]);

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

  const change = useCallback((next: Scene, again = false) => setHistory((h) => (again ? amend(h, next) : commit(h, next))), []);

  const edit = (next: Scene, id: string | null, clip?: Clip) => {
    if (id && id === saved.id) return setMode("analyze");
    if (unsaved && !window.confirm("This scene has changes that aren't saved. Leave them?")) return;
    pendingSave.current = null;
    setSaving(false);
    setSource(clip ?? null);
    if (clip !== watching?.clip || watching?.compare) setWatching(null);
    setHistory(begin(next));
    setOpened((n) => n + 1);
    setSaved({ id, scene: next });
    searchId.current++;
    setBusy(false);
    setResults(null);
    setComparison(null);
    setPanel("plan");
    setMode("analyze");
  };

  const save = async () => {
    if (pendingSave.current) return;
    const request = Symbol();
    pendingSave.current = request;
    setSaving(true);
    try {
      const result = await api.saveScene(scene, saved.id);
      // A different scene may have opened while the server was writing this one.
      if (pendingSave.current === request) setSaved({ id: result.id, scene });
      listScenes();
    } catch (error) {
      onProblem(error);
    } finally {
      if (pendingSave.current === request) {
        pendingSave.current = null;
        setSaving(false);
      }
    }
  };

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
    setComparison(null);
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

  const openMatch = (moment: Moment) => {
    if (!sceneResults) return;
    const end = Math.min(moment.game.duration_s, Math.max(moment.end, moment.start + Math.ceil(sceneResults.scene.seconds)));
    const compare = moment.view ? otherSide(sceneResults.scene) : sceneResults.scene;
    api.game(moment.game.id).then((clip) => {
      setWatching({ clip, range: { start: moment.start, end }, compare });
      setMode("watch");
    }, onProblem);
  };

  const sceneList = <SceneList scenes={scenes} openId={saved.id}
    onNew={() => edit(emptyScene(), null)} onDelete={remove}
    onOpen={(id) => api.scene(id).then((s) => edit(fromSaved(s), s.id), onProblem)} />;
  const currentSource = source?.game.id === gameId ? source : null;
  const error = problem && <div className="problem" role="alert">{problem} <button onClick={() => { setProblem(null); if (!watching) setMode("analyze"); }}>Close</button></div>;

  const menu = <LayerMenu layers={layers} toggle={toggleLayer} art={art} />;
  const controls = <VisionToggle vision={vision} onChange={setVision} />;
  const resume = opened > 0 || unsaved || saved.id !== null;
  return <>
    <Activity mode={mode === "analyze" ? "visible" : "hidden"}>
      <div className="studio">
        <header className="studio-nav">
          <a href="/">Ghostline</a>
          <nav><a href="/games.html">Games</a><a href="/?search">Search</a><span aria-current="page">Scenes &amp; analysis</span></nav>
          <button popoverTarget="scenes">{I.folder} My scenes {I.down}</button>
          <div id="scenes" popover="auto" className="drawer" onClick={(e) => {
            if ((e.target as Element).closest("button:not(.quiet)")) e.currentTarget.hidePopover();
          }}>
            <h2>My scenes<button aria-label="Close scenes" className="quiet" popoverTarget="scenes" popoverTargetAction="hide">{I.nope}</button></h2>
            {sceneList}
          </div>
        </header>
        <div className="studio-title">
          {currentSource && <button className="quiet" onClick={() => {
            if (watching?.clip !== currentSource || watching.compare) {
              const start = scene.origin!.start;
              setWatching({ clip: currentSource, range: { start, end: Math.min(currentSource.end, start + scene.seconds) }, compare: null });
            }
            setMode("watch");
          }}>{I.back}Replay</button>}
          <input aria-label="Scene name" value={scene.name} onChange={(e) => change({ ...scene, name: e.target.value })} />
          {I.pencil}
          <span className="gap" />
          {health?.demo && <span className="sub">Demo</span>}
          {currentSource && <div className="origin"><span>{currentSource.game.event} · Game {currentSource.game.game_number}</span><Patch clip={currentSource} /></div>}
          <button className="main" onClick={save} disabled={saving || (!unsaved && saved.id !== null)}>{saving ? "Saving…" : !unsaved && saved.id ? "Saved" : "Save scene"}</button>
        </div>
        <SceneView key={opened} scene={scene} buildings={buildings} layers={layers} art={art} vision={vision}
          source={currentSource} change={change} controls={controls}
          showDrawings={() => { if (!layers.marks) toggleLayer("marks"); }}
          layerMenu={menu}
          canUndo={history.past.length > 0} canRedo={history.future.length > 0}
          onUndo={() => setHistory(undo)} onRedo={() => setHistory(redo)}
          comparison={comparison} onClose={() => setComparison(null)} onReplay={openMatch}
          panel={panel} onPlan={() => { setComparison(null); setPanel("plan"); }}
          onSimilar={() => setPanel(sceneResults || busy ? "matches" : "search")}
          searchPanel={panel === "matches" ? <>
            <div className="match-heading"><h2>{busy ? "Searching…" : `${sceneResults?.moments.length ?? 0} matches`}</h2>
              <button onClick={() => setPanel("search")}>{I.filter} Filters</button></div>
            {sceneResults && <MomentList moments={sceneResults.moments} open={comparison} onOpen={setComparison} />}
            {!busy && <button className="main" onClick={search}>{I.find} Search again</button>}
          </> : <>
            <SearchPanel scene={scene} change={change} methods={health?.methods ?? []}
              method={method ?? health?.methods[0] ?? ANYTHING} setMethod={setMethod}
              otherGames={otherGames} setOtherGames={setOtherGames} anyRole={anyRole} setAnyRole={setAnyRole}
              busy={busy} onSearch={search} />
            {sceneResults && <button onClick={() => setPanel("matches")}>Show last results</button>}
          </>} />
      </div>
    </Activity>
    {mode === "watch" && !watching && !problem && <p role="status">Loading replay…</p>}
    {watching && <div hidden={mode !== "watch"}>
      <ReplayFrame active={mode === "watch"} back={resume ? "Analysis" : "Games"} game={watching.clip.game} menu={menu}
        leave={() => resume ? setMode("analyze") : location.assign("/games.html")}>
        <ClipView
          searchStyle detailedMap splitFeed active={mode === "watch"}
          clip={watching.clip} range={watching.range} layers={layers} art={art} vision={vision} compare={watching.compare}
          controls={controls}
          onAnalyze={(t, range) => {
            const from = range?.start ?? Math.min(t, watching.clip.end - 1);
            const to = range?.end ?? Math.min(from + COPY_S, watching.clip.end);
            edit(copyClip(watching.clip, from, to), null, watching.clip);
          }}
        />
      </ReplayFrame>
    </div>}
    {error}
  </>;
}
