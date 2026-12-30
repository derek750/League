import { useEffect, useState } from "react";
import { api, type GameSummary } from "./api";
import { patchLabel } from "./hud/Patch";

type Props = { openId: string | null; onOpen: (id: string) => void; onProblem: (e: unknown) => void };

export function GameList({ openId, onOpen, onProblem }: Props) {
  const [text, setText] = useState("");
  const [games, setGames] = useState<GameSummary[] | null>(null);

  useEffect(() => {
    let current = true;
    const wait = setTimeout(() => api.games(text).then((found) => current && setGames(found), onProblem), 150);
    return () => {
      current = false;
      clearTimeout(wait);
    };
  }, [text, onProblem]);

  return (
    <>
      <input type="search" placeholder="Team, event, date or patch" aria-label="Find a game" value={text} onChange={(e) => setText(e.target.value)} />
      {games?.length === 0 && <p className="empty">No games match that.</p>}
      <ul className="list">
        {games?.map((g) => (
          <li key={g.id}>
            <button className={g.id === openId ? "open" : ""} onClick={() => onOpen(g.id)} title={`${g.blue} v ${g.red}. ${g.event}$`}>
              <strong>{g.blue}</strong>
              <strong>{g.red}</strong>
              <span className="sub">{g.league} · Game {g.game_number}</span>
              <span className="game-meta sub">{g.date} <span className="patch-label">{patchLabel(g.patch)}</span></span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
