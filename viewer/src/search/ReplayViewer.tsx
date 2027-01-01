/** The game viewer's playback and HUD, presented in the search page's visual style. */
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api, type Clip, type GameSummary, type Moment, type Team } from "../api";
import { ClipView } from "../ClipView";
import { VisionToggle } from "../hud/VisionToggle";
import { LayerMenu } from "../LayerMenu";
import { useLayers } from "../map/layers";
import { useHotkeys } from "./useHotkeys";
import { I, tip } from "./bits";
import { shownPart } from "./clips";
import { useArt } from "./art";
import "./replayViewer.css";

export type Playback = { t: number; playing: boolean };

type Props = { wholeGame?: boolean; art: boolean; initial: Playback; close: (playback: Playback) => void } &
  ({ moment: Moment; gameId?: never } | { gameId: string; moment?: never });

export function ReplayViewer(props: Props) {
  const { art, moment, initial, close } = props;
  const id = moment ? moment.game.id : props.gameId;
  const back = moment ? "Results" : "Games";
  const pictures = useArt();
  const [clip, setClip] = useState<Clip | null>(null);
  const game = moment?.game ?? clip?.game;
  const [problem, setProblem] = useState("");
  const [layers, toggleLayer] = useLayers();
  const [vision, setVision] = useState<Team | null>(null);
  const last = useRef(initial);
  const part = moment && shownPart(moment);
  const range = useRef(part ? { start: part.from, end: part.to } : null).current;
  const remember = useCallback((t: number, playing: boolean) => { last.current = { t, playing }; }, []);
  const leave = () => close(last.current);
  useEffect(() => {
    let active = true;
    api.game(id, 0).then((loaded) => { if (active) setClip(loaded); }, (error: unknown) => {
      if (active) setProblem(error instanceof Error ? error.message : "The replay could not be loaded.");
    });
    return () => { active = false; };
  }, [id]);

  return <ReplayFrame back={back} leave={leave} game={game} menu={<LayerMenu layers={layers} toggle={toggleLayer} art={art} />}>
    {problem ? <p role="alert">{problem}</p> : !clip ? <p role="status">Loading replay…</p> : <ClipView
      searchStyle splitFeed detailedMap={pictures.map === "render"} clip={clip} range={range} layers={layers} art={art} active compare={null} vision={vision}
      initialWhole={props.wholeGame} initialTime={initial.t} autoplay={initial.playing} onPlayback={remember}
      onAnalyze={(t, selected) => {
        const end = selected?.end ?? clip.end;
        const from = Math.floor(Math.min(t, end - 1));
        const to = Math.min(end, from + 30);
        const query = new URLSearchParams({ game: clip.game.id, from: String(from), to: String(to), analyze: "1" });
        location.assign(`/games.html#${query}`);
      }}
      controls={<VisionToggle vision={vision} onChange={setVision} />}
    />}
  </ReplayFrame>;
}

export function ReplayFrame({ active = true, back, leave, game, menu, children }: {
  active?: boolean; back: "Games" | "Results" | "Analysis"; leave: () => void; game?: GameSummary; menu: ReactNode; children: ReactNode;
}) {
  useHotkeys((key) => {
    if (!active) return;
    if (key === "Escape" && document.querySelector(".statpanel, :popover-open")) return;
    return key === "Escape" || key === "f" ? leave : undefined;
  });

  const analysis = back === "Analysis";
  const destination = analysis ? "Games" : back;

  return <section className="replay-viewer" aria-label="Game viewer">
    <header className="viewer-heading">
      <button onClick={analysis ? () => location.assign("/games.html") : leave}
        {...tip(`Back to ${destination.toLowerCase()}`, analysis ? undefined : "Esc")}>
        {I.back}<span>{destination}</span>
      </button>
      {analysis && <button className="return-analysis" onClick={leave} {...tip("Return to analysis", "Esc")}>
        <span>Analysis</span>{I.on}
      </button>}
      <span className="viewer-game">{game && `${game.event} · Game ${game.game_number} · ${game.date}`}</span>
      {menu}
    </header>
    {children}
  </section>;
}
