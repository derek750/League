import { useCallback, useEffect, useState } from "react";
import { api, type Clip, type Health } from "./api";
import { ClipView } from "./ClipView";
import { GameList } from "./GameList";
import { LayerMenu } from "./LayerMenu";
import { useLayers } from "./map/layers";
import { emptyScene } from "./scene";

const NOTHING = emptyScene();

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [clip, setClip] = useState<Clip | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [layers, toggleLayer] = useLayers();
  const onProblem = useCallback((e: unknown) => setProblem(e instanceof Error ? e.message : String(e)), []);

  useEffect(() => void api.health().then(setHealth, onProblem), [onProblem]);

  return (
    <div className="app">
      <nav className="sidebar">
        <h1>Ghostline</h1>
        {health?.demo && <p className="notice">Made-up games, not real matches</p>}
        <GameList openId={clip?.game.id ?? null} onOpen={(id) => api.game(id, 0).then(setClip, onProblem)} onProblem={onProblem} />
        <LayerMenu layers={layers} toggle={toggleLayer} />
      </nav>
      {clip ? (
        <ClipView clip={clip} range={null} layers={layers} art={health?.art ?? false} scene={NOTHING} actions={() => null} />
      ) : (
        <main className="stage blank"><p>Choose a game to watch it.</p></main>
      )}
      {problem && <div className="problem" role="alert">{problem} <button onClick={() => setProblem(null)}>Close</button></div>}
    </div>
  );
}
