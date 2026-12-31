/** The right half: plays to start from, then what was found. */
import { memo, useEffect, useMemo, useRef, useState } from "react";
import type { Moment, Scene, Team } from "../api";
import { clock } from "../playback";
import { I, Thing, tip } from "./bits";
import { momentId, shownPart, useClip } from "./clips";
import { Drawing, Figures } from "./figures";
import { summary } from "./happened";
import { around, clubs, crop, lay, partOf, slotsOf, type Box, type Laid } from "./play";
import { PLAYS } from "./plays";
import { Ground, Standing } from "./scenery";
import type { Said } from "./SearchPage";

const PREVIEW_SPEED = 5;
const HOLD_S = 5; // of game time a preview rests at its end
const MOST_ICONS = 5;

type Props = {
  scene: Scene; said: Said | null; step: number; moments: Moment[] | null; possibleFrom: number; busy: "searching" | "reading" | null; open: Moment | null; good: Set<string>; more: boolean;
  onOpen: (m: Moment) => void; onFull: () => void; onMark: (m: Moment, mark: "good" | "bad") => void; onMore: () => void; onPlay: (play: Scene) => void; onStep: (step: number) => void; onAny: () => void;
};

export function Results({ scene, said, step, moments, possibleFrom, busy, open, good, more, onOpen, onFull, onMark, onMore, onPlay, onStep, onAny }: Props) {
  const top = useRef<HTMLElement>(null);
  const filtered = !said && (scene.clock !== null || scene.contains.length > 0);
  const seen = useMemo(() => ([0, 1] as const).map((view) => { // the drawing as each side would play it
    const laid = lay(scene, view);
    return { laid, box: crop(laid.scene) };
  }), [scene]);
  const handlers = useRef({ onOpen, onFull, onMark });
  handlers.current = { onOpen, onFull, onMark };
  const act = useMemo<Pick<Props, "onOpen" | "onFull" | "onMark">>(() => ({ // the same ones every time, so cards aren't drawn again for nothing
    onOpen: (m) => handlers.current.onOpen(m), onFull: () => handlers.current.onFull(), onMark: (m, mark) => handlers.current.onMark(m, mark),
  }), []);
  const missing = said && [...said.answer.ignored, ...(said.answer.unchecked_games ? [`${said.answer.unchecked_games} games nobody has checked yet`] : [])];
  useEffect(() => { top.current?.scrollTo(0, 0); }, [said?.answer, scene.origin]);
  return (
    <section className={`results ${busy === "searching" && moments ? "stale" : ""}`} aria-label="Results" aria-busy={busy !== null} ref={top}>
      {busy && <div className={`busy ${busy}`} role="status"><i />{busy === "reading" && <p>Reading your play</p>}</div>}
      {said && (
        <div className="said">
          <p>{I.find}<span>{said.text}</span></p>
          {(said.answer.steps?.length ?? 0) > 0 && (
            <ol>
              {said.answer.steps!.map((s, i) => <li key={i}><button aria-pressed={i === step} onClick={() => onStep(i)}><b>{i + 1}</b>{s.says}</button></li>)}
            </ol>
          )}
          {missing!.length > 0 && <p className="missing">Not searched: {missing!.join(", ")}</p>}
        </div>
      )}
      {!moments ? !busy && (
        <>
          <h2>Start from a play</h2>
          <div className="grid">
            {PLAYS.map((play) => {
              const around = crop(play);
              return (
                <div className="card" key={play.name}>
                  <button className="open" onClick={() => onPlay(play)}>
                    <span className="shot"><Tile box={around}><Standing clip={null} buildings={[]} t={0} box={around} /><Drawing scene={play} k={around[2] / 480} /></Tile></span>
                    <strong>{play.name}</strong>
                  </button>
                </div>
              );
            })}
          </div>
        </>
      ) : moments.length ? (
        <>
          <div className="grid">
            {moments.map((m, i) => (
              <Result key={momentId(m)} moment={m} index={i} {...seen[m.view]} seconds={scene.seconds} step={said ? step : -1} possible={i === possibleFrom}
                now={m === open} good={good.has(momentId(m))} {...act} />
            ))}
          </div>
          {more && <button className="more" onClick={onMore}>Show more</button>}
        </>
      ) : !busy && <div className="empty"><p>No matches</p>{filtered && <button onClick={onAny}>Clear filters</button>}</div>}
      <footer>Ghostline was created under Riot Games' "Legal Jibber Jabber" policy using assets owned by Riot Games. Riot Games does not endorse or sponsor this project.</footer>
    </section>
  );
}

const Tile = ({ box, children }: { box: Box; children: React.ReactNode }) => (
  <svg viewBox={`${box[0]} ${box[1]} ${box[2]} ${box[2]}`} aria-hidden><Ground shade={0.34} />{children}</svg>
);

/** A team's name, in its colour if it is the one that made the play. */
const Club = ({ name, team, side }: { name: string; team: Team; side: Team }) => <span className={team === side ? `did ${team}` : undefined}>{name}</span>;

type ResultProps = {
  moment: Moment; index: number; laid: Laid; box: Box; seconds: number; step: number; possible: boolean; now: boolean; good: boolean;
  onOpen: (m: Moment) => void; onFull: () => void; onMark: (m: Moment, mark: "good" | "bad") => void;
};

const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** One moment: where it was, who was there and what came of it. Pointing at it plays it in place. */
const Result = memo(function Result({ moment, index, laid, box, seconds, step, possible, now, good, onOpen, onFull, onMark }: ResultProps) {
  const clip = useClip(moment);
  const [over, setOver] = useState(false);
  const part = partOf(moment, step, seconds);
  const t = usePreview(over, part.from, part.to);
  const { from, to } = shownPart(moment);
  const near = clip ? around(clip, laid, part.to) : [];
  const [blue, red] = [near.filter((slot) => slot < 5).length, near.filter((slot) => slot >= 5).length];
  const names = clubs(moment);
  const { game } = moment;
  return (
    <>
      {possible && <h2 className="wide">Possible</h2>}
      <div className={`card ${now ? "now" : ""}`} data-id={momentId(moment)} onPointerEnter={(e) => setOver(e.pointerType !== "touch" && !calm.matches)} onPointerLeave={() => setOver(false)}>
        <button className="open" aria-label={`Watch result ${index + 1}, ${names.us} v ${names.them}, ${clock(part.from)}`} onClick={() => onOpen(moment)} onDoubleClick={() => now && onFull()}>
          <span className="shot">
            <Tile box={box}>
              {clip && <Standing clip={clip} buildings={[]} t={Math.floor(t)} box={box} />}
              {clip && <Figures clip={clip} t={t} k={box[2] / 480} lit={slotsOf(laid.scene.players.length ? laid.scene : ANYONE)} from={part.from} life={Math.max(12, seconds)} />}
            </Tile>
            <span className="got">{clip && summary(clip, from, to).slice(0, MOST_ICONS).map((h) => <span key={`${h.kind}-${h.team}`} className={h.team ?? ""}><Thing kind={h.kind} team={h.team} />{h.count > 1 && <b>{h.count}</b>}</span>)}</span>
            <time>{clock(part.from)}</time>
          </span>
          <strong data-tip={`${game.event}, game ${game.game_number}, ${game.date}`}><Club name={names.us} team="us" side={laid.side} /> v <Club name={names.them} team="them" side={laid.side} /></strong>
          <span className="pips" data-tip={blue + red ? `At least ${blue} v ${red} around the play` : undefined}>
            {([["us", blue], ["them", red]] as const).map(([team, n]) => <span key={team} className={team}>{Array.from({ length: n }, (_, i) => <i key={i} />)}</span>)}
          </span>
        </button>
        <span className="rank">{index + 1}</span>
        <span className="marks">
          <button className="good" aria-pressed={good} {...tip("Good match")} onClick={() => onMark(moment, "good")}>{I.tick}</button>
          <button {...tip("Bad match")} onClick={() => onMark(moment, "bad")}>{I.nope}</button>
        </span>
      </div>
    </>
  );
});

/** Stands in for a step nobody was drawn in: everybody matters. */
const ANYONE = { players: [{ team: "us", role: null }, { team: "them", role: null }] } as unknown as Scene;

/** The end of the play, or the play running while the card is pointed at. */
function usePreview(on: boolean, from: number, to: number): number {
  const [t, setT] = useState(to);
  useEffect(() => {
    if (!on) return;
    const began = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      setT(Math.min(to, from + (((now - began) / 1000) * PREVIEW_SPEED) % (to - from + HOLD_S)));
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [on, from, to]);
  return on ? Math.min(to, Math.max(from, t)) : to;
}
