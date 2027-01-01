/** The game viewer's playback and HUD, presented in the search page's visual style. */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Clip, type Moment, type Team } from "../api";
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

type Props = { art: boolean; initial: Playback; close: (playback: Playback) => void } &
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
  useHotkeys((key) => {
    if (key === "Escape" && document.querySelector(".statpanel, :popover-open")) return;
    return key === "Escape" || key === "f" ? leave : undefined;
  });

  useEffect(() => {
    let active = true;
    api.game(id, 0).then((loaded) => { if (active) setClip(loaded); }, (error: unknown) => {
      if (active) setProblem(error instanceof Error ? error.message : "The replay could not be loaded.");
    });
    return () => { active = false; };
  }, [id]);

  return <section className="replay-viewer" aria-label="Game viewer">
    <header className="viewer-heading">
      <button onClick={leave} {...tip(`Back to ${back.toLowerCase()}`, "Esc")}>{I.back}<span>{back}</span></button>
      <span className="viewer-game">{game && `${game.event} · Game ${game.game_number} · ${game.date}`}</span>
      <LayerMenu layers={layers} toggle={toggleLayer} art={art} />
    </header>
    {problem ? <p role="alert">{problem}</p> : !clip ? <p role="status">Loading replay…</p> : <ClipView
      searchStyle splitFeed detailedMap={pictures.map === "render"} clip={clip} range={range} layers={layers} art={art} active compare={null} vision={vision}
      initialTime={initial.t} autoplay={initial.playing} onPlayback={remember}
      onAnalyze={(t, selected) => {
        const end = selected?.end ?? clip.end;
        const from = Math.floor(Math.min(t, end - 1));
        const to = Math.min(end, from + 30);
        const query = new URLSearchParams({ game: clip.game.id, from: String(from), to: String(to), analyze: "1" });
        window.open(`/games.html#${query}`, "ghostline-games");
      }}
      controls={<VisionToggle vision={vision} onChange={setVision} />}
    />}
  </section>;
}
