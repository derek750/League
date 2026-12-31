import { ReplayChat, type ChatLog } from "./ReplayChat";
import { useMemo, useState, type ReactNode } from "react";
import { type Clip, type Scene } from "./api";
import { patchName } from "./economy";
import { Feed } from "./hud/Feed";
import { Timeline } from "./hud/Timeline";
import { Timers } from "./hud/Timers";
import { usePlayer } from "./hud/usePlayer";
import { newPlan, project, revise, type Instruction, type Plan } from "./hypothetical";
import type { Layers } from "./map/layers";
import { MapView } from "./map/MapView";
import { clipPicture, scenePicture } from "./map/picture";
import { clock, type Spot } from "./playback";
import { useKeys } from "./useKeys";
import "./hypothetical.css";

type Props = {
  clip: Clip; opening: Turn | null; conversation: ChatLog; at: number; layers: Layers; art: boolean; controls: ReactNode;
  close: () => void; keep: (scene: Scene) => void;
};

type Turn = { text: string; plan: Plan };
const destinations: [Instruction["target"], Instruction["lane"], string][] = [
  ["outer", "top", "Top outer"], ["outer", "mid", "Mid outer"], ["outer", "bot", "Bot outer"],
  ["dragon", null, "Dragon"], ["herald", null, "Herald"], ["baron", null, "Baron"],
  ["base", null, "Base"], ["hold", null, "Hold"], ["pin", null, "Map pin"],
];

export function Hypothetical({ clip, opening, conversation, at, layers, art, controls, close, keep }: Props) {
  const [history, setHistory] = useState<Turn[]>(() => opening ? [opening] : []);
  const [pin, setPin] = useState<Spot | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [slot, setSlot] = useState(0);
  const [destination, setDestination] = useState(0);
  const plan = useMemo(() => history.at(-1)?.plan ?? newPlan(), [history]);
  const branch = useMemo(() => project(clip, at, plan), [clip, at, plan]);
  const player = usePlayer(0, plan.seconds);
  useKeys(player);
  const now = at + player.t;
  const recorded = now <= clip.end ? clipPicture(clip, now, layers, new Set(), null) : null;
  const picture = scenePicture(branch.scene, clip.buildings, player.t, layers);
  picture.mirrored = clip.view === 1;
  for (const r of branch.reports) {
    const kill = r.events.at(-1);
    if (!r.id || r.missing || !kill || kill.hp !== 0 || kill.t > player.t) continue;
    const tower = picture.buildings.find((b) => b.id === r.id);
    if (tower) tower.down = true;
  }
  const earnings = branch.reports.filter((r) => !r.missing && r.health.gold > 0);
  const objectiveGold = (team: string) => earnings.filter((r) => r.team === team).reduce((sum, r) => sum + r.gold, 0);

  const rewind = () => {
    if (player.playing) player.toggle();
    player.seek(0);
  };
  const apply = (text: string, intent: Parameters<typeof revise>[2]) => {
    const next = revise(clip, plan, intent, pin);
    // Reject the entire edit if one order is impossible.
    project(clip, at, next);
    setHistory([...history, { text, plan: next }]);
    setProblem("");
  };
  const direct = () => {
    rewind();
    const who = clip.players[slot];
    const [target, lane, title] = destinations[destination];
    const side = clip[who.team].side;
    try {
      apply(side + " " + who.role + " → " + title, {
        orders: [{ side, actors: [who.role], target, lane, hp: null, delay: 0, shift: null }],
        question: null, lookup: null, seconds: null,
      });
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Choose another order.");
    }
  };
  const patch = clip.game.patch ? patchName(clip.game.patch) : "unknown";
  const missing = clip.players.length - branch.scene.players.length;
  return (
    <main className="stage hypothetical">
      <header className="tools">
        <button onClick={close}>← Original scene</button>
        <h2>Hypothetical · {clock(at)}</h2>
        <span className="sub">Patch {patch}</span>
        <span className="gap" />
        <button disabled={busy || !history.length} onClick={() => {
          rewind();
          setHistory(history.slice(0, -1));
          setProblem("");
        }}>Undo order</button>
        <button className="main" disabled={busy || !history.length} onClick={() => keep(branch.scene)}>Use as editable scene</button>
      </header>
      <div className="fork-layout">
        <div className="fork-maps">
          <section>
            <h2>Original <time>{clock(now)}</time></h2>
            {recorded ? <MapView picture={recorded} art={art} panning={false} cursor="default" /> : <p>Recording ended</p>}
          </section>
          <section>
            <h2>Hypothetical <time>+{player.t.toFixed(1)}s</time></h2>
            <MapView picture={picture} art={art} panning={false} cursor="crosshair" onTap={(spot) => {
              setPin(spot);
              setDestination(destinations.length - 1);
            }} />
          </section>
        </div>
        <aside>

          <p className="sub">Frozen at {clock(at)} · {plan.seconds}s plan. Unassigned players hold.</p>
          {!!missing && <p className="sub">{missing} missing or dead at the fork. Only live observations are placed.</p>}
          {earnings.length > 1 && <section className="forecast">
            <h2>Projected local gold</h2>
            <p>Blue +{objectiveGold("blue")}g · Red +{objectiveGold("red")}g</p>
            <p className="sub">Plates and listed last hits. Farm and later objective use excluded.</p>
          </section>}
          {history.length > 1 && <details>
            <summary>Earlier messages ({history.length - 1})</summary>
            {history.slice(0, -1).map(({ text }, index) => <p className="coach-order" key={index}>{text}</p>)}
          </details>}
          {history.length > 0 && <p className="coach-order">{history.at(-1)!.text}</p>}
          {branch.lines.map((line) => <p key={line}>{line}</p>)}
          {branch.warnings.map((line) => <p className="sub" key={line}>{line}</p>)}
          <ReplayChat clip={clip} now={Math.min(clip.end, Math.floor(now))}
            scene={{ from: at, to: at + plan.seconds }} log={conversation} onPending={setBusy}
            pause={() => { if (player.playing) player.toggle(); }} seek={(t) => player.seek(t - at)}
            order={(text, intent) => { apply(text, intent); rewind(); }}
            projection={[...branch.lines, ...branch.reports.map((r) => r.missing ? r.name + " · damage unknown" :
              r.name + " · " + Math.round(r.opening - r.hp) + " estimated damage, " + Math.ceil(r.hp) +
              " HP left, " + r.gold + "g projected over " + plan.seconds + "s.")]} />
          {problem && <p role="alert">{problem}</p>}
          <details>
            <summary>Edit orders locally</summary>
            <select aria-label="Champion" value={slot} onChange={(e) => setSlot(Number(e.target.value))}>
              {clip.players.map((p, i) => <option key={i} value={i}>{clip[p.team].side} {p.role} · {p.champion}</option>)}
            </select>
            <select aria-label="Destination" value={destination} onChange={(e) => setDestination(Number(e.target.value))}>
              {destinations.map(([, , title], i) => <option key={title} value={i}>{title}</option>)}
            </select>
            <button disabled={busy} onClick={direct}>Apply order</button>
            <p className="sub">Click the hypothetical map to set a pin{pin && " · " + pin.u.toFixed(2) + ", " + pin.v.toFixed(2)}.</p>
          </details>
          {branch.reports.map((r) => {
            const last = r.missing ? undefined : r.events.filter((event) => event.t <= player.t).at(-1);
            const remaining = last?.hp ?? r.opening;
            const threshold = r.health.thresholds.find((hp) => hp < remaining);
            const plates = r.events.filter((event) => event.plate);
            return <section className="forecast" key={r.name}>
              <h2>{r.name}</h2>
              <p>{Math.ceil(remaining)} / {r.health.max} HP · {Math.round(r.health.armor)} armor at start</p>
              <p className="sub">{r.note}</p>
              {!!r.health.thresholds.length && <p>Plate HP · {r.health.thresholds.map((v, i) => (i ? r.health.thresholds[i-1] : r.health.max) - v).join(" / ")}</p>}
              {!!r.health.thresholds.length && <p className="sub">
                {threshold == null ? "No plates left" : Math.ceil(remaining - threshold) + " HP to next break"}
              </p>}
              {!r.missing && [...r.perHit].map(([name, value]) => <p key={name}>{name} · {value.toFixed(1)} per first auto</p>)}
              {r.missing ? <p className="sub">Auto damage and rewards unavailable. Refresh champion stats with ghostline art.</p> : <>
              <h3>At +{plan.seconds}s</h3>
              <p>{Math.round(r.opening - r.hp)} damage · {Math.ceil(r.hp)} HP left</p>
              <p>{r.team} · {r.health.gold ? r.gold + " local gold" : "rewards unmodeled"} {r.hp === 0 && r.health.xp > 0 && "· " + r.health.xp + " base XP"}</p>
              {plates.map((event, i) => <button key={i} onClick={() => player.seek(event.t)}>Plate · +{event.t.toFixed(1)}s · {event.gold}g</button>)}
              {r.hp === 0 && <button onClick={() => player.seek(r.events.at(-1)!.t)}>Down · +{r.events.at(-1)!.t.toFixed(1)}s</button>}
              </>}
            </section>;
          })}
          <p className="sub">Stats {clip.stats_patch ? patchName(clip.stats_patch) : "unavailable"} · straight paths, uninterrupted autos, minions present at towers. Excludes abilities, runes, penetration, eye hits, wave damage and fighting. Set starting HP in chat to refine an estimate.</p>
          {recorded && (layers.objectives || layers.feed) && <h2>Original replay · {clock(now)}</h2>}
          {recorded && layers.objectives && <Timers clip={clip} second={Math.floor(now)} />}
          {recorded && layers.feed && <Feed clip={clip} second={Math.floor(now)} art={art} from={at} onSeek={(t) => player.seek(t - at)} />}
        </aside>
      </div>
      <Timeline player={player} clip={clip} offset={at} whole controls={controls} />
    </main>
  );
}
