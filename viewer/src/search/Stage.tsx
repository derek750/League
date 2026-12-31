/** The left half: the map with its controls, for drawing a play and for watching a result. */
import { memo, useEffect, useMemo, useRef, useState } from "react";
import type { Building, Clip, Moment, Scene, Team } from "../api";
import { goldAt, bagAt, slotsOf as itemSlots, teamGold, thousands } from "../economy";
import { usePlayer } from "../hud/usePlayer";
import { icon, item, portrait, ultimate } from "../map/art";
import { clock, hudAt, ultLeft } from "../playback";
import { setSeconds } from "../scene";
import { useArt } from "./art";
import { I, Picker, roleIcon, Slider, Thing, tip } from "./bits";
import { Board } from "./Board";
import { gapsIn, momentId, shownPart } from "./clips";
import { inWords, summary, timeline } from "./happened";
import { clamp, foe, LONGEST_S, nextSeat, PERSON, SEATS, SHORTEST_S, slotsOf } from "./play";
import { fateOf } from "./figures";
import type { Said } from "./SearchPage";
import { useHotkeys } from "./useHotkeys";

const SPEEDS = [0.5, 1, 2, 4];
const LEAD_S = 2; // playing starts this long before the part that matches
const SEEK_S = 2;
const EVENT_LEAD_S = 1.5;
const TIMES: { value: Scene["clock"]; name: string; range: [number, number] }[] = [
  { value: null, name: "Any time", range: [0, 9999] }, { value: [0, 839], name: "Before 14:00", range: [0, 840] },
  { value: [840, 1500], name: "14:00 to 25:00", range: [840, 1500] }, { value: [1501, 9999], name: "After 25:00", range: [1500, 9999] },
];
const KINDS = { kill: "With a kill", tower: "With a tower taken", dragon: "With a dragon taken", herald: "With Herald taken", baron: "With Baron taken" };

export type Watching = {
  moment: Moment; clip: Clip | null; part: { from: number; to: number }; index: number; total: number; mark: "good" | "bad" | null;
  onBack: () => void; onStep: (by: number) => void; onMark: (mark: "good" | "bad") => void; onLike: () => void;
};
type Props = {
  buildings: Building[]; scene: Scene; said: Said | null; step: number; watching: Watching | null; full: boolean; onFull: (on: boolean) => void;
  change: (scene: Scene) => void; canUndo: boolean; onUndo: () => void; onClear: () => void;
};

export function Stage({ buildings, scene, said, step, watching, full, onFull, change, canUndo, onUndo, onClear }: Props) {
  const [current, setCurrent] = useState("us-jungle");
  const [fresh, setFresh] = useState<string | null>(null); // the pin just drawn, which Delete takes away again
  const [hot, setHot] = useState<number | null>(null);
  const [mine, setMine] = useState(false);
  const [turned, setTurned] = useState(false);
  const pointed = useRef<string | null>(null);

  const { moment = null, clip = null } = watching ?? {};
  const range = moment ? shownPart(moment) : { from: 0, to: 0 };
  const run = usePlayer(range.from, range.to);
  const first = watching ? clamp(watching.part.from - LEAD_S, range.from, range.to) : 0;
  const real = turned && moment?.view === 1;
  const lit = useMemo(() => slotsOf(scene), [scene]);
  const marks = useMemo(() => (clip ? timeline(clip, range.from, range.to) : []), [clip, range.from, range.to]);

  // A result plays as soon as it is here, from just before the part that matches.
  const shown = clip && moment && `${momentId(moment)}/${watching!.part.from}`;
  useEffect(() => {
    if (!shown) return;
    setHot(null);
    run.play(first);
  }, [shown]);

  // A drawing that was replaced, by a starter play or undo, starts with a player who is in it.
  const ids = scene.players.map((p) => p.id).join();
  useEffect(() => {
    if (!SEATS.some((s) => s.id === current) && !scene.players.some((p) => p.id === current)) setCurrent(scene.players[0]?.id ?? "us-jungle");
  }, [ids]);

  const pick = (id: string) => { setCurrent(id); setFresh(null); };
  const remove = (id: string) => {
    change({ ...scene, origin: null, players: scene.players.filter((p) => p.id !== id) });
    pick(id);
  };
  const drawn = (next: Scene, id: string) => {
    change(next);
    const after = nextSeat(next, id); // on to the next player, so nobody has to go back to the buttons
    setFresh(after ? id : null);
    setCurrent(after ?? id);
  };

  const toggle = () => (run.t >= run.to ? run.play(first) : run.toggle());
  const hop = (way: 1 | -1) => {
    const stops = marks.map((m) => m.t - EVENT_LEAD_S);
    const next = way > 0 ? stops.find((s) => s > run.t + 0.1) : stops.findLast((s) => s < run.t - 1);
    if (next !== undefined || way < 0) run.seek(next ?? first);
  };
  const back = () => (full ? onFull(false) : watching?.onBack());

  useHotkeys((key) => {
    if (watching) {
      return {
        Escape: back, ArrowUp: () => watching.onStep(-1), ArrowDown: () => watching.onStep(1), ArrowLeft: () => run.seek(run.t - SEEK_S), ArrowRight: () => run.seek(run.t + SEEK_S),
        ",": () => hop(-1), ".": () => hop(1), " ": toggle, g: () => watching.onMark("good"), b: () => watching.onMark("bad"), d: () => setMine(!mine), f: () => onFull(!full),
      }[key];
    }
    if (key === "Delete" || key === "Backspace") {
      const has = (id: string | null) => id !== null && scene.players.some((p) => p.id === id);
      const id = [pointed.current, current, fresh].find(has);
      return id ? () => remove(id) : undefined;
    }
    const seat = SEATS.find((s) => s.key === key);
    return seat && (() => pick(seat.id));
  });

  const second = Math.floor(run.t);
  return (
    <section className="stage" aria-label="Map">
      <div className="bar" id="top">
        {watching ? (
          <>
            <button className="icon" {...tip(full ? "Leave full screen" : "Back to your drawing", "Esc")} onClick={back}>{I.back}</button>
            <Score moment={watching.moment} clip={clip} second={second} real={real} />
            <span className="pager">
              <button className="icon" {...tip("Previous result", "↑")} disabled={watching.index < 1} onClick={() => watching.onStep(-1)}>{I.back}</button>
              <span>{watching.index + 1}<i>/{watching.total}</i></span>
              <button className="icon" {...tip("Next result", "↓")} disabled={watching.index >= watching.total - 1} onClick={() => watching.onStep(1)}>{I.on}</button>
            </span>
          </>
        ) : (
          <>
            <Seats team="us" whose="Our" scene={scene} current={current} onPick={pick} />
            <Seats team="them" whose="Their" scene={scene} current={current} onPick={pick} />
            <span className="push">
              <button className="icon" {...tip("Undo", "⌘ Z")} disabled={!canUndo} onClick={onUndo}>{I.undo}</button>
              <button className="icon" {...tip("Clear the map")} disabled={!scene.players.length} onClick={onClear}>{I.bin}</button>
            </span>
          </>
        )}
      </div>
      <div className="squad" id="left">{full && clip && <Squad clip={clip} second={second} team={real ? "them" : "us"} real={real} hot={hot} onHot={setHot} />}</div>
      <Board
        buildings={buildings} pointed={pointed} draw={{ scene, current, hint: !said, onPick: pick, onDraw: drawn, onRemove: remove }}
        watch={watching && {
          clip, t: run.t, from: range.from, lit, life: clamp(scene.seconds, 12, 30), names: full, hot, turned: real, ghost: mine ? scene : null, full,
          onHot: setHot, onPress: toggle, onFull: () => onFull(!full),
        }}
      />
      <div className="squad" id="right">
        {full && clip && <><Squad clip={clip} second={second} team={real ? "us" : "them"} real={real} hot={hot} onHot={setHot} /><Feed clip={clip} second={second} real={real} /></>}
      </div>
      <div className="bar" id="bottom">
        {watching ? (
          <>
            <span className="run">
              <button className="icon" {...tip("Play or pause", "Space")} onClick={toggle}>{run.playing ? I.pause : run.t >= run.to ? I.again : I.play}</button>
              <button className="icon quiet" {...tip("Previous event", ",")} onClick={() => hop(-1)}>{I.before}</button>
              <button className="icon quiet" {...tip("Next event", ".")} onClick={() => hop(1)}>{I.after}</button>
            </span>
            <Scrub run={run} part={watching.part} clip={clip} marks={marks} real={real} starts={said ? watching.moment.step_starts ?? [] : []} onSeek={(t) => run.seek(t)} />
            <button id="full" className="icon" {...tip(full ? "Leave full screen" : "Full screen", "F")} onClick={() => onFull(!full)}>{full ? I.small : I.full}</button>
            <span className="br" />
            <span className="marks">
              <button className="good" aria-pressed={watching.mark === "good"} data-tip="Good match" data-key="G" onClick={() => watching.onMark("good")}>{I.tick}Good match</button>
              <button data-tip="Hide it" data-key="B" onClick={() => watching.onMark("bad")}>{I.nope}Bad match</button>
              <button id="like" {...tip("Find similar moments")} disabled={!clip} onClick={watching.onLike}>{I.find}<span>Find similar</span></button>
            </span>
            <span className="how">
              <a className="button icon toggle" href={gameLink(watching.moment, range)} target="ghostline-games" {...tip("Watch the whole game")}>{I.out}</a>
              {watching.moment.view === 1 && (
                <button className="icon toggle" aria-pressed={turned} {...tip(turned ? "Turn it to match your drawing" : "Played from red side. Show it that way")} onClick={() => setTurned(!turned)}>{I.swap}</button>
              )}
              <button className="icon toggle" aria-pressed={mine} {...tip("Your drawing", "D")} onClick={() => setMine(!mine)}>{I.pencil}</button>
              <span className="seg" role="group" aria-label="Speed">{SPEEDS.map((x) => <button key={x} aria-pressed={run.speed === x} onClick={() => run.setSpeed(x)}>{x}×</button>)}</span>
            </span>
          </>
        ) : said ? <Wants said={said} step={step} /> : (
          <>
            <label className="field" data-tip="How long the play takes">{I.watch}
              <Slider label="How long the play takes, in seconds" min={SHORTEST_S} max={LONGEST_S} value={Math.round(scene.seconds)} onChange={(s) => change(setSeconds(scene, s))} />
            </label>
            <Picker label="Game time" lead={I.clock} options={TIMES} chosen={Math.max(0, TIMES.findIndex((o) => o.value?.join() === scene.clock?.join()))} onChoose={(value) => change({ ...scene, clock: value })} />
            <span className="kinds" role="group" aria-label="Must include">
              {Object.entries(KINDS).map(([kind, says]) => {
                const on = scene.contains.includes(kind);
                return <button key={kind} className="icon toggle" aria-pressed={on} {...tip(says)} onClick={() => change({ ...scene, contains: on ? scene.contains.filter((c) => c !== kind) : [...scene.contains, kind] })}><Kind kind={kind} /></button>;
              })}
            </span>
          </>
        )}
      </div>
    </section>
  );
}

/** The team's own replay viewer, at this moment. */
const gameLink = (m: Moment, { from, to }: { from: number; to: number }): string => `/games.html#${new URLSearchParams({ game: m.game.id, from: String(from), to: String(to) })}`;

/** An event without a side, for the filters. */
function Kind({ kind }: { kind: string }) {
  const { icons } = useArt();
  if (kind === "kill" || !icons) return <Thing kind={kind} />;
  return <img className="i" src={icon(kind === "tower" ? "tower" : `pit-${kind}`)} alt="" />;
}

function Seats({ team, whose, scene, current, onPick }: { team: Team; whose: string; scene: Scene; current: string; onPick: (id: string) => void }) {
  const { icons } = useArt();
  return (
    <div className={`team ${team}`}>
      {SEATS.filter((s) => s.team === team).map(({ id, role, key }) => (
        <button key={id} className={scene.players.some((p) => p.id === id) ? "drawn" : ""} aria-pressed={current === id} {...tip(`${whose} ${PERSON[role]}`, key)} onClick={() => onPick(id)}>
          {icons ? <img src={roleIcon(role)} alt="" /> : role[0].toUpperCase()}<kbd>{key}</kbd>
        </button>
      ))}
    </div>
  );
}

/** What a sentence asks for beyond the drawing, for the coach to check. */
function Wants({ said, step }: { said: Said; step: number }) {
  const read = said.answer.steps?.[step];
  if (!read) return <p className="wants">{said.answer.understood}</p>;
  const list = (name: string, all: string[]) => all.length > 0 && <p><b>{name}</b>{all.map((w) => <span key={w}>{w}</span>)}</p>;
  return <div className="wants">{list("Must", read.must)}{list("Better if", read.better)}</div>;
}

const Score = memo(function Score({ moment, clip, second, real }: { moment: Moment; clip: Clip | null; second: number; real: boolean }) {
  const { icons } = useArt();
  const hud = clip && hudAt(clip.hud, second);
  const club = (team: Team) => {
    const hue = real ? foe(team) : team;
    const gold = clip && teamGold(clip, team, second);
    return (
      <div className={`club ${hue}`}>
        <strong>{moment[team]}</strong>
        {hud && (
          <span className="stock">
            {gold !== null && <span>{icons ? <span className="coin" /> : "Gold"}<b>{thousands(gold)}</b></span>}
            <span><Thing kind="tower" team={hue} /><b>{hud[team].towers ?? 0}</b></span>
            <span><Thing kind="dragon" team={hue} /><b>{hud[team].dragons?.length ?? 0}</b></span>
          </span>
        )}
      </div>
    );
  };
  const kills = (team: Team) => <b className={`kills ${real ? foe(team) : team}`}>{hud ? hud[team].kills ?? 0 : ""}</b>;
  const [left, right]: Team[] = real ? ["them", "us"] : ["us", "them"];
  const { game } = moment;
  return (
    <div className="score">
      {club(left)}{kills(left)}
      <span className="when" data-tip={`${game.event}, game ${game.game_number}, ${game.date}`}><time>{clock(second)}</time><small>{game.league} · {game.date}</small></span>
      {kills(right)}{club(right)}
    </div>
  );
});

type ScrubProps = {
  run: ReturnType<typeof usePlayer>; part: { from: number; to: number }; clip: Clip | null; marks: ReturnType<typeof timeline>; real: boolean; starts: number[]; onSeek: (t: number) => void;
};

/** The timeline: what matched, what happened, and where nobody was seen. */
function Scrub({ run, part, clip, marks, real, starts, onSeek }: ScrubProps) {
  const [at, setAt] = useState<{ x: number; t: number } | null>(null);
  const length = Math.max(1, run.to - run.from);
  const place = (t: number) => `${(clamp((t - run.from) / length, 0, 1) * 100).toFixed(2)}%`;
  const gaps = useMemo(() => (clip ? gapsIn(clip, run.from, run.to) : []), [clip, run.from, run.to]);
  return (
    <div className="scrub">
      <i className="part" style={{ left: place(part.from), right: `calc(100% - ${place(part.to)})` }} />
      {gaps.map((g) => <i key={g.start} className="gap" data-tip={`Nobody seen for ${g.end - g.start} s`} style={{ left: place(g.start), right: `calc(100% - ${place(g.end)})` }} />)}
      {marks.map((m) => (
        <button key={`${m.t}-${m.kind}-${m.team}`} className={m.team ? (real ? foe(m.team) : m.team) : ""} style={{ left: `${m.at * 100}%` }} {...tip(`${inWords(m)}, ${clock(m.t)}`)} onClick={() => onSeek(m.t - EVENT_LEAD_S)}>
          <Thing kind={m.kind} team={m.team && (real ? foe(m.team) : m.team)} />{m.count > 1 && <b>{m.count}</b>}
        </button>
      ))}
      {starts.length > 1 && starts.map((s, i) => <span key={i} className="step" style={{ left: place(s) }}>{i + 1}</span>)}
      <input
        type="range" aria-label="Time" min={run.from} max={run.to} step={0.05} value={run.t} style={{ "--at": place(run.t) } as React.CSSProperties}
        onChange={(e) => { if (run.playing) run.toggle(); onSeek(Number(e.target.value)); }}
        onPointerMove={(e) => { const b = e.currentTarget.getBoundingClientRect(); setAt({ x: e.clientX - b.left, t: run.from + clamp((e.clientX - b.left) / b.width, 0, 1) * length }); }}
        onPointerLeave={() => setAt(null)}
      />
      {at && <span className="hover" style={{ left: at.x }}>{clock(at.t)}</span>}
    </div>
  );
}

const Face = ({ champion }: { champion: string }) => {
  const { icons } = useArt();
  return icons ? <img src={portrait(champion)} alt={champion} /> : <i>{champion.slice(0, 2)}</i>;
};

type SquadProps = { clip: Clip; second: number; team: Team; real: boolean; hot: number | null; onHot: (slot: number | null) => void };

/** Full screen: five player cards for one side. */
const Squad = memo(function Squad({ clip, second, team, real, hot, onHot }: SquadProps) {
  const { icons } = useArt();
  const hud = hudAt(clip.hud, second);
  return clip.players.map((p, slot) => {
    if (p.team !== team) return null;
    const { kills = 0, deaths = 0, assists = 0, level = 1, ult_at } = hud.players[slot];
    const dead = fateOf(clip, slot, second)?.kind === "dead";
    const gold = goldAt(clip.purses?.[slot], second);
    const bag = itemSlots(bagAt(clip.bags?.[slot], second), clip.items);
    const wait = ultLeft(p.ult_cooldowns ?? [], level, ult_at, second);
    const known = level >= 6 && (p.ult_cooldowns?.length ?? 0) > 0;
    return (
      <div key={slot} className={`player ${real ? foe(team) : team} ${dead ? "dead" : ""} ${hot === slot ? "hot" : ""}`} onPointerEnter={() => onHot(slot)} onPointerLeave={() => onHot(null)}>
        <span className="face"><Face champion={p.champion} /><b>{level}</b></span>
        <strong>{p.name}</strong>
        <span className="kda">{kills}/{deaths}/{assists}</span>
        <span className={`ult ${known && !wait ? "" : "off"}`} data-tip={level < 6 ? "No ultimate yet" : !known ? "Cooldown not known" : wait ? `Ultimate back within ${wait} s` : "Ultimate ready"}>{icons ? <img src={ultimate(p.champion)} alt="" /> : "R"}</span>
        <span className="purse">{gold && <><b>{Math.floor(gold.money / 5) * 5}</b><i>{thousands(gold.earned)}</i></>}</span>
        <span className="bag">
          {Array.from({ length: 6 }, (_, i) => bag.slots[i]).map((s, i) => <span key={i} data-tip={s?.name}>{s && <img src={item(s.name)} alt={s.name} />}{s && s.count > 1 && <b>{s.count}</b>}</span>)}
          <span className="ward" data-tip={bag.trinket ?? undefined}>{bag.trinket && <img src={item(bag.trinket)} alt={bag.trinket} />}</span>
        </span>
      </div>
    );
  });
});

const FEED = 4;

/** The latest kills and what was taken. */
const Feed = memo(function Feed({ clip, second, real }: { clip: Clip; second: number; real: boolean }) {
  const counted = new Set(summary(clip, clip.start, clip.end).map((h) => h.kind));
  const recent = clip.events.filter((e) => counted.has(e.kind) && e.t <= second).slice(-FEED).reverse();
  const hue = (team: Team) => (real ? foe(team) : team);
  const face = (slot: number | null | undefined) => slot != null && <span className={`face ${hue(clip.players[slot].team)}`}><Face champion={clip.players[slot].champion} /></span>;
  return (
    <div className="feed">
      {recent.map((e, i) => (
        <div key={`${e.t}-${e.kind}-${e.target ?? i}`} className={e.team ? hue(e.team) : ""}>
          <time>{clock(e.t)}</time>
          {face(e.actor)}
          {e.kind === "kill" ? <>{I.kill}{face(e.target)}{e.assists.length > 0 && <i>+{e.assists.length}</i>}</> : <Thing kind={e.kind} team={e.team && hue(e.team)} />}
        </div>
      ))}
    </div>
  );
});
