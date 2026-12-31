import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { api, type Clip, type ContextAnswer, type ContextMatch, type Team, type View } from "./api";
import { comparisonWindow, outcome } from "./contextComparison";
import { Feed, describe } from "./hud/Feed";
import { Patch, patchLabel } from "./hud/Patch";
import { Timeline } from "./hud/Timeline";
import { Timers } from "./hud/Timers";
import { usePlayer } from "./hud/usePlayer";
import type { Layers } from "./map/layers";
import { MapView } from "./map/MapView";
import { clipPicture } from "./map/picture";
import { clock, recordingGaps, type Spot } from "./playback";
import { useKeys } from "./useKeys";
import "./contextSearch.css";

type Props = { host: HTMLElement | null; vision: Team | null; source: Clip; at: number; layers: Layers; art: boolean; close: () => void; controls: ReactNode };

export function SearchFromHere({ host, vision, source, at, layers, art, close, controls }: Props) {
  const [text, setText] = useState("");
  const [pin, setPin] = useState<Spot | null>(null);
  const [answer, setAnswer] = useState<ContextAnswer | null>(null);
  const [selected, setSelected] = useState<{ match: ContextMatch; clip: Clip } | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  useEffect(() => () => { generation.current++; }, [source.game.id]);
  const search = async () => {
    const current = ++generation.current;
    setBusy(true); setProblem(""); setAnswer(null); setSelected(null);
    try {
      const result = await api.fromHere({ game_id: source.game.id, decision_second: at, text, pin, lead_s: 10, after_s: 60, k: 10 });
      if (current === generation.current) setAnswer(result);
    } catch (error) {
      if (current === generation.current) setProblem(error instanceof Error ? error.message : "Search failed.");
    } finally {
      if (current === generation.current) setBusy(false);
    }
  };
  const open = async (match: ContextMatch) => {
    const current = ++generation.current;
    setBusy(true); setProblem("");
    try {
      // The viewer uses the real map. Side ownership is resolved when reporting facts.
      const clip = await api.game(match.replay.game.id, 0);
      if (current === generation.current) setSelected({ match, clip });
    } catch (error) {
      if (current === generation.current) setProblem(error instanceof Error ? error.message : "Replay could not be opened.");
    } finally {
      if (current === generation.current) setBusy(false);
    }
  };
  const preview = clipPicture(source, at, layers, new Set(), null, vision);
  if (pin) {
    const point: [number, number] = source.view ? [1 - pin.v, 1 - pin.u] : [pin.u, pin.v];
    preview.marks.push({ id: "search-pin", kind: "text", points: [point], text: "Search area", start: 0, end: null });
  }
  const form = (
      <aside className="context-form">
        <form onSubmit={(event) => { event.preventDefault(); void search(); }}>
          <p className="sub">Either team. Name Blue or Red in your query to choose one.</p>
          <label>Describe a different decision<textarea value={text} onChange={(event) => setText(event.target.value)} maxLength={300} rows={4} placeholder="What if we stayed bot for plates and they took Herald?" /></label>
          <p className="sub">Your sentence goes to OpenRouter. Replay context stays on this computer.</p>
          <p className="sub">Click the map to focus an area{pin ? ` · ${pin.u.toFixed(2)}, ${pin.v.toFixed(2)}` : " (optional)"}.</p>
          {pin && <button type="button" onClick={() => setPin(null)}>Clear map pin</button>}
          <button className="main" disabled={busy || !text.trim()}>{busy ? "Loading…" : "Find recorded plays"}</button>
        </form>
        {problem && <p role="alert">{problem}</p>}
        {answer && <section aria-live="polite"><h3>Understood as</h3><p>{answer.understood}</p><p className="sub">{answer.view == null ? "Either team" : answer.view === 0 ? "Blue team" : "Red team"}</p>
          {!!answer.ignored.length && <p>Not searched: {answer.ignored.join("; ")}</p>}
          {answer.message && <p>{answer.message}</p>}
          {answer.matches.map((match) => <article key={`${match.replay.game.id}-${match.decision_second}-${match.replay.view}`}>
            <button disabled={busy} onClick={() => void open(match)}>{match.replay.us} v {match.replay.them} · {clock(match.decision_second)}</button>
            <p>{patchLabel(match.replay.game.patch)} · {Math.round(match.starting_fit * 100)}% starting fit · {Math.round(match.action_fit * 100)}% action fit · {Math.round(match.coverage * 100)}% starting coverage</p>
            <p>Source {match.source_view === 0 ? "Blue" : "Red"} → match {match.replay.view === 0 ? "Blue" : "Red"}</p>
            <p>{match.replay.steps[0]}</p><p>{match.differences[0]}</p>
            <details><summary>Matching facts and differences</summary>{match.facts.map((fact) => <p key={fact.feature}>{fact.feature}: {fact.detail} · {Math.round(fact.coverage * 100)}% coverage</p>)}
              {match.differences.map((difference) => <p key={difference}>{difference}</p>)}
              <p>Decision {match.anchor_offset_s}s before the story starts at {clock(match.first_action_second)}.</p>
            </details>
          </article>)}
        </section>}
      </aside>
  );
  return <main className={`stage context-search${host ? " with-sidebar" : ""}`}>
    <header className="tools">{!host && <button onClick={close}>← Replay</button>}<h2>Search from here · {clock(at)}</h2><Patch clip={source} /></header>
    <div className="context-layout">
      {host ? createPortal(form, host) : form}
      {selected && answer ? <Comparison key={`${selected.clip.game.id}-${selected.match.decision_second}`} source={source} at={at}
        selected={selected} view={selected.match.source_view} vision={vision} layers={layers} art={art} controls={controls}
        back={() => setSelected(null)} /> : <div className="context-preview"><MapView picture={preview} art={art}
          panning={false} cursor="crosshair" onTap={(spot) => setPin(source.view ? { u: 1 - spot.v, v: 1 - spot.u } : spot)} />
          <p>{pin ? "Area pinned" : "Your replay"} · {clock(at)}</p></div>}
    </div>
  </main>;
}

type CompareProps = Omit<Props, "close" | "host"> & { selected: { match: ContextMatch; clip: Clip }; view: View; back: () => void };
function Comparison({ source, at, selected: { match, clip }, view, vision, layers, art, back, controls }: CompareProps) {
  const window = comparisonWindow(source, at, clip, match.decision_second, match.duration_s);
  const player = usePlayer(window.from, window.to);
  useKeys(player);
  useEffect(() => { player.seek(0); }, []);
  const sourceGaps = useMemo(() => recordingGaps(source), [source]);
  const matchingGaps = useMemo(() => recordingGaps(clip), [clip]);
  const panes = [{ clip: source, anchor: at, view, title: "Your replay", cuts: sourceGaps }, { clip, anchor: match.decision_second, view: match.replay.view, title: "Matching replay", cuts: matchingGaps }];
  return <section className="context-comparison">
    <header><button onClick={back}>← Results</button><span>Elapsed {player.t.toFixed(1)}s · zero is the decision</span></header>
    <div className="context-panes">{panes.map(({ clip: replay, anchor, view: side, title, cuts }) => {
      const now = anchor + player.t, result = outcome(replay, anchor, player.t, cuts);
      const selectedSide = side === replay.view ? "us" : "them";
      return <section className="context-pane" key={title}>
        <header><h2>{title} <time>{clock(now)}</time></h2><Patch clip={replay} /></header>
        <MapView picture={clipPicture(replay, now, layers, new Set(), null, vision)} art={art} panning={false} cursor="default" />
        <Timers clip={replay} second={Math.floor(now)} />
        <div className="context-outcome"><h3>Recorded since the decision · {Math.max(0, player.t).toFixed(1)}s</h3>
          {result.gains.map((gain) => <p key={gain.team}>{gain.team === selectedSide ? "We" : "They"}: {gain.plates} plates · {gain.gold == null ? "earned gold unknown" : `${gain.gold >= 0 ? "+" : ""}${gain.gold} total earned gold`}</p>)}
          <p className="sub">Team income includes other sources. These are recorded examples of different decisions.</p>
          {!!result.gaps.length && <p role="status">Recording cut crosses this interval; position coverage is incomplete.</p>}
          {result.events.map((event, i) => <button key={i} onClick={() => player.seek(event.t - anchor)}>{clock(event.t)} · {describe(replay, event)}</button>)}
        </div>
        <Feed clip={replay} second={Math.floor(now)} art={art} from={anchor + window.from} onSeek={(time) => player.seek(time - anchor)} />
        <Timeline player={player} clip={replay} offset={anchor} whole />
        {player.t >= window.to && <p>Shared comparison endpoint · {replay.end === anchor + window.to ? title + " ended" : "window complete"}</p>}
      </section>;
    })}</div>
    <Timeline player={player} clip={null} whole controls={controls} />
  </section>;
}
