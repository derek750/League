/** The screen Ghostline opens with: draw or describe a play, and watch pro teams run it. */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Answer, type Building, type Health, type Moment, type Scene } from "../api";
import { toggleCamp, type Cleared } from "../camps";
import { amend, begin, commit, undo } from "../history";
import { emptyScene } from "../scene";
import { ArtProvider, useFoundArt } from "./art";
import { I, Tips, Toast, type Note } from "./bits";
import { momentId, useClip } from "./clips";
import { forSearch, partOf, sceneOf } from "./play";
import { Results } from "./Results";
import { Shapes } from "./scenery";
import { ReplayViewer, type Playback } from "./ReplayViewer";
import { Stage } from "./Stage";
import { useHotkeys } from "./useHotkeys";

const PAGE = 12;
const FOUND = 48; // asked for at once, so "Show more" is instant
const TOLD = 30; // the same for a sentence
const LONGEST = 300; // the same as [ask] in config.toml
const KEPT_SEARCHES = 20;

/** A sentence and what it found. */
export type Said = { text: string; answer: Answer };
/** What is being searched: the drawing, or a sentence with the drawing of its chosen step. */
type Draft = { scene: Scene; said: Said | null; step: number };

const kept = new Map<string, Moment[]>(); // recent searches, so undo is instant

export function SearchPage() {
  const [health, setHealth] = useState<Health | null>(null);
  const [buildings, setBuildings] = useState<Building[]>([]);
  const [history, setHistory] = useState(() => begin<Draft>({ scene: emptyScene(), said: null, step: 0 }));
  const [found, setFound] = useState<Moment[] | null>(null);
  const [busy, setBusy] = useState<"searching" | "reading" | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState<Moment | null>(null);
  const [full, setFull] = useState(false);
  const [viewerStart, setViewerStart] = useState<Playback | null>(null);
  const [resume, setResume] = useState<Playback | null>(null);
  const [clears, setClears] = useState<Record<string, Cleared>>({});
  const [note, setNote] = useState<Note | null>(null);
  const [text, setText] = useState("");
  const words = useRef<HTMLInputElement>(null);
  const asking = useRef(0);
  const art = useFoundArt(health?.art);
  const { scene, said, step } = history.now;

  const onProblem = useCallback((e: unknown) => setNote({ text: e instanceof Error ? e.message : String(e) }), []);
  useEffect(() => {
    api.health().then(setHealth, onProblem);
    api.map().then(setBuildings, onProblem);
  }, [onProblem]);

  useEffect(() => setText(said?.text ?? ""), [said]); // the box shows the sentence on screen, and nothing once a drawing takes over

  /* Searching. The drawing is searched whenever it changes; a sentence only when it is sent. */
  const wanted = said || !scene.players.length ? null : forSearch({ ...scene, name: "Drawing", notes: "" });
  const key = wanted && JSON.stringify(wanted);
  useEffect(() => {
    setLimit(PAGE);
    if (!key) return setFound(null);
    const again = kept.get(key);
    if (again) return setFound(again);
    let current = true;
    setBusy("searching");
    api.find(JSON.parse(key), FOUND).then((moments) => {
      kept.set(key, moments);
      if (kept.size > KEPT_SEARCHES) kept.delete(kept.keys().next().value!);
      if (current) setFound(moments);
    }, (e) => { if (current) { setFound([]); onProblem(e); } }).finally(() => { if (current) setBusy(null); });
    return () => { current = false; setBusy(null); };
  }, [key, onProblem]);

  const change = (next: Draft, again = false) => {
    asking.current++; // an answer still on its way is no longer wanted
    setBusy(null);
    setNote(null);
    close();
    setHistory((h) => (again ? amend(h, next) : commit(h, next)));
  };

  const ask = async () => {
    if (!text.trim() || busy === "reading") return;
    const id = ++asking.current;
    setNote(null);
    close();
    setBusy("reading");
    words.current?.blur();
    try {
      const answer = await api.ask(text, TOLD);
      if (id !== asking.current) return;
      const first = Math.max(0, answer.steps?.findIndex((s) => s.players.length > 0) ?? 0);
      setLimit(PAGE);
      setHistory((h) => commit(h, { scene: sceneOf(answer.steps?.[first]), said: { text: text.trim(), answer }, step: first }));
    } catch (e) {
      if (id === asking.current) onProblem(e);
    } finally {
      if (id === asking.current) setBusy(null);
    }
  };

  /* Search results stay in the same order while a replay is open. */
  const all = said ? [...said.answer.matches, ...said.answer.possible] : found;
  const visible = all;
  const page = visible && visible.slice(0, limit);
  const possibleFrom = said && said.answer.possible.length ? page!.findIndex((m) => said.answer.possible.includes(m)) : -1;
  const index = open && visible ? visible.indexOf(open) : -1;
  const clip = useClip(open, onProblem);
  const part = open && partOf(open, said ? step : -1, scene.seconds);

  /* Watching */
  const watch = (m: Moment) => {
    setOpen(m);
    requestAnimationFrame(() => {
      document.querySelector(".card.now")?.scrollIntoView({ block: "nearest" });
      if (innerWidth <= 900) document.querySelector(".stage")?.scrollIntoView();
    });
  };
  // The viewer fills this page while keeping the browser window and its controls intact.
  const go = (at?: Playback) => { setViewerStart(at ?? (part ? { t: part.from, playing: true } : null)); setFull(true); };
  function close() {
    setOpen(null);
    setFull(false);
  }
  const goTo = (by: number) => {
    const next = visible?.[index + by];
    if (!next) return;
    if (index + by >= limit) setLimit(limit + PAGE);
    watch(next);
  };

  const canUndo = history.past.length > 0;
  const back = () => { asking.current++; setBusy(null); close(); setHistory(undo); };
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "z" || e.shiftKey || e.target === words.current) return;
      e.preventDefault();
      if (note?.undo) note.undo();
      else if (canUndo && !open) back();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });
  useHotkeys((pressed) => (pressed === "/" ? () => words.current?.focus() : undefined));

  return (
    <ArtProvider value={art}>
      <Shapes />
      <div className={`app ${full ? "viewer-open" : ""} ${open ? "watching" : ""}`}>
        <header>
          <h1>Ghostline</h1>
          <form id="ask" onSubmit={(e) => { e.preventDefault(); ask(); }}>
            <input
              ref={words} id="words" type="search" aria-label="Describe a play" autoComplete="off" maxLength={LONGEST} value={text}
              placeholder={health && !health.sentences ? "Describe a play (needs an OpenRouter key)" : "Describe a play"}
              onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") e.currentTarget.blur(); }}
            />
            <button className="main" aria-label="Find" data-tip="Find. Only your words are sent, to Claude through OpenRouter" data-key="Enter" disabled={busy === "reading"}>{I.find}</button>
          </form>
          <nav>{health?.demo && <span className="tag">Made-up games</span>}<a href="/games.html" target="ghostline-games">Games</a></nav>
        </header>
        <main>
          <Stage
            buildings={buildings} scene={scene} said={said} step={step} active={!full} resume={resume} onViewer={go}
            change={(next) => change({ scene: next, said: null, step: 0 })} canUndo={canUndo} onUndo={back}
            onClear={() => { setText(""); change({ scene: { ...scene, players: [], origin: null }, said: null, step: 0 }); }}
            watching={open && part ? {
              moment: open, clip, part, index, total: visible?.length ?? 0,
              onBack: close, onStep: goTo,
            } : null}
          />
          <Results
            scene={scene} said={said} step={step} moments={page} possibleFrom={possibleFrom} busy={busy} open={open} more={(visible?.length ?? 0) > limit}
            onOpen={(m) => { if (m !== open) watch(m); }} onFull={() => go()} onMore={() => setLimit(limit + PAGE)}
            onPlay={(play) => change({ scene: { ...play, clock: scene.clock, contains: scene.contains }, said: null, step: 0 })}
            onStep={(i) => setHistory((h) => amend(h, { ...h.now, step: i, scene: sceneOf(said?.answer.steps?.[i]) }))}
            onAny={() => change({ scene: { ...scene, clock: null, contains: [] }, said: null, step: 0 })}
          />
        </main>
        {full && open && viewerStart && <ReplayViewer key={momentId(open)} moment={open} initial={viewerStart} art={health?.art ?? false}
          cleared={clears[open.game.id]} onCamp={(clip, t, camp) => setClears((old) => ({ ...old, [clip.game.id]: toggleCamp(clip, t, old[clip.game.id] ?? {}, camp) }))}
          close={(at) => { setResume(at); setFull(false); }} />}
      </div>
      {note && <Toast note={note} onGone={() => setNote(null)} />}
      <Tips />
    </ArtProvider>
  );
}
