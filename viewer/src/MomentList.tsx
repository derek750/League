import { patchLabel } from "./hud/Patch";
import type { Moment } from "./api";
import { clock } from "./playback";

type Open = { open: Moment | null; onOpen: (m: Moment) => void };

export function MomentList({ moments, open, onOpen }: Open & { moments: Moment[] }) {
  if (!moments.length) return <p className="empty">No moments fit those filters. Try a wider time range or another event.</p>;
  return (
    <ol className="list">
      {moments.map((m) => (
        <li key={m.rank}>
          <button className={m === open ? "open" : ""} onClick={() => onOpen(m)} title={`${m.game.date}. ${Math.round(m.coverage * 100)}% of positions known.`}>
            <strong>{m.rank}. {m.us} v {m.them}</strong>
            <span className="game-meta sub">{clock(m.start)} to {clock(m.end)}
              <span className="patch-label">{patchLabel(m.game.patch)}</span>
            </span>
            {m.steps.length
              ? m.steps.map((step, i) => <span key={i} className="sub">{step}</span>)
              : <span className="sub">{m.contains.length ? m.contains.join(", ") : "no kills or objectives"}</span>}
          </button>
        </li>
      ))}
    </ol>
  );
}
