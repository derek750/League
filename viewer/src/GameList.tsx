import { useEffect, useState } from "react";
import { api, type GameSummary } from "./api";
import { clock } from "./playback";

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
            <button className={g.id === openId ? "open" : ""} onClick={() => onOpen(g.id)}>
              <strong>{g.blue} v {g.red}</strong>
              <span className="sub">{g.event}, game {g.game_number}</span>
              <span className="sub">{g.date}, {clock(g.duration_s)}{g.patch && `, patch ${g.patch}`}</span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
