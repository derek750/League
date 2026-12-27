import type { Moment } from "./api";
import { clock } from "./playback";

type Props = { moments: Moment[] | null; open: Moment | null; onOpen: (m: Moment) => void };

export function MomentList({ moments, open, onOpen }: Props) {
  if (!moments) return <p className="empty">Build a scene in Practice, then find similar moments.</p>;
  if (!moments.length) return <p className="empty">No moments fit those filters. Try a wider time range or another event.</p>;
  return (
    <ol className="list">
      {moments.map((m) => (
        <li key={m.rank}>
          <button className={m === open ? "open" : ""} onClick={() => onOpen(m)}>
            <strong>{m.rank}. {m.us} v {m.them}</strong>
            <span className="sub">{clock(m.start)} to {clock(m.end)}, {m.game.date}</span>
            <span className="sub">{m.contains.length ? m.contains.join(", ") : "no kills or objectives"}</span>
            <span className="sub">{Math.round(m.coverage * 100)}% of positions known</span>
          </button>
        </li>
      ))}
    </ol>
  );
}
