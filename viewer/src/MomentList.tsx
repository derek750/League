import { patchLabel } from "./hud/Patch";
import type { Answer, Moment } from "./api";
import { clock } from "./playback";

type Open = { open: Moment | null; onOpen: (m: Moment) => void };

export function MomentList({ moments, ...rest }: Open & { moments: Moment[] | null }) {
  if (!moments) return <p className="empty">Describe a play above, or open a scene in Analyze and find similar moments.</p>;
  if (!moments.length) return <p className="empty">No moments fit those filters. Try a wider time range or another event.</p>;
  return <Moments moments={moments} {...rest} />;
}

/** What a sentence found: the confirmed moments, then the ones the data can't settle. */
export function AnswerList({ answer, ...rest }: Open & { answer: Answer }) {
  const found = answer.total_matches + answer.total_possible;
  return (
    <div className="answer">
      <p><span className="sub">Understood as</span> {answer.understood}</p>
      {answer.ignored.length > 0 && <p className="unsearched"><span className="sub">Not searched</span> {answer.ignored.join(", ")}</p>}
      {answer.unchecked_games > 0 && <p className="sub">What teams did at dragon and Baron isn't known for {answer.unchecked_games} games, so they are left out.</p>}
      {found === 0 && <p className="empty">Nothing fits. Try asking for less.</p>}
      {found > 0 && <Group title="Matches" total={answer.total_matches} moments={answer.matches} {...rest} />}
      {answer.total_possible > 0 && (
        <Group title="Possible" note="Too few positions to tell what a team did at dragon." total={answer.total_possible} moments={answer.possible} {...rest} />
      )}
    </div>
  );
}

function Group({ title, note, total, moments, ...rest }: Open & { title: string; note?: string; total: number; moments: Moment[] }) {
  return (
    <section>
      <h2>{title} <span className="sub">{total > moments.length ? `newest ${moments.length} of ${total}` : total}</span></h2>
      {note && <p className="sub">{note}</p>}
      <Moments moments={moments} {...rest} />
    </section>
  );
}

function Moments({ moments, open, onOpen }: Open & { moments: Moment[] }) {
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
