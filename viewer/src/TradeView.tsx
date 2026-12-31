import { useMemo, useState } from "react";
import { api, type Clip } from "./api";
import { Feed } from "./hud/Feed";
import { Timeline } from "./hud/Timeline";
import { Timers } from "./hud/Timers";
import { usePlayer } from "./hud/usePlayer";
import type { Layers } from "./map/layers";
import { MapView } from "./map/MapView";
import { clipPicture, scenePicture } from "./map/picture";
import { clock } from "./playback";
import { assumptions, forkAt, simulate, supported, type Assumptions, type Order } from "./trade";
import { useKeys } from "./useKeys";
import "./trade.css";

type Props = { clip: Clip; start: number; layers: Layers; art: boolean; close: () => void };

const fields: [keyof Assumptions, string, number][] = [
  ["seconds", "Duration (s)", 90], ["speed", "Speed (units/s)", 800],
  ["next", "HP to first plate", 900], ["siege", "Duo + wave DPS", 1000],
  ["after", "DPS after break", 1000], ["wave", "Wave lasts (s)", 90],
  ["herald", "Herald clear (s)", 90],
];

export function TradeView(props: Props) {
  const [start, setStart] = useState(props.start);
  return <TradePreview key={start} {...props} start={start} jump={() => setStart(900)} />;
}

function TradePreview({ clip, start, layers, art, close, jump }: Props & { jump: () => void }) {
  const [preset, setPreset] = useState(false);
  const [sandbox, setSandbox] = useState(false);
  const [order, setOrder] = useState<Order>("stay");
  const [params, setParams] = useState(assumptions);
  const [text, setText] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const fork = useMemo(() => forkAt(clip, start, sandbox, preset), [clip, start, sandbox, preset]);
  const result = useMemo(() => typeof fork === "string" ? null : simulate(fork, order, params), [fork, order, params]);
  const player = usePlayer(start, start + (result?.end ?? params.seconds));
  useKeys(player);
  const elapsed = player.t - start;
  const replay = player.t <= clip.end ? clipPicture(clip, player.t, layers, new Set(), null) : null;
  const preview = result && scenePicture(result.scene, clip.buildings, elapsed, layers);
  if (preview) preview.mirrored = clip.view === 1;
  const events = result ? [
    ...Object.entries(result.arrivals).map(([role, at]) => ({ label: role + " arrives", at })),
    ...result.plates.map((at, i) => ({ label: "Plate " + (i + 1), at })),
    ...(result.objective ? [{ label: "Herald", at: result.secure }] : []),
  ].filter((event) => event.at <= result.end).sort((a, b) => a.at - b.at) : [];
  const restart = () => {
    if (player.playing) player.toggle();
    player.seek(start);
  };
  const send = async () => {
    if (!text.trim() || busy) return;
    restart();
    setBusy(true);
    try {
      const intent = await api.interpret(text);
      if (intent.action === "unsupported") {
        setReply("Try “Stay bot for plates” or “Rotate the duo to Herald for 45 seconds”.");
        return;
      }
      if (intent.action !== "duration") setOrder(intent.action);
      const seconds = intent.seconds;
      if (seconds != null) setParams((old) => ({ ...old, seconds }));
      const answers = {
        stay: "Blue duo pushes bot. Red top and jungle take Herald.",
        rotate: "Blue duo rotates. I’ll stop at first contact.",
        duration: `Same orders, now previewing up to ${seconds} seconds.`,
      };
      setReply(answers[intent.action]);
      setText("");
    } catch (error) {
      setReply(error instanceof Error ? error.message : "Couldn’t read that order. Use the buttons below.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="stage trade">
      <header className="tools">
        <button onClick={close}>← Back</button>
        <h2>Herald for bot plates</h2>
        {start !== 900 && clip.start <= 900 && clip.end >= 900 && <button onClick={jump}>Start at 15:00</button>}
        <span className="sub">From {clock(start)} · Patch {clip.game.patch ?? "unknown"}</span>
      </header>
      <div className="trade-layout">
        <div className="trade-maps">
          <section>
            <h2>Recorded <time>{clock(player.t)}</time></h2>
            {replay ? <MapView picture={replay} art={art} panning={false} cursor="default" /> : <p>Recording ended</p>}
          </section>
          <section>
            <h2>SIM {preset ? "· Preset" : ""} · {order === "stay" ? "Stay bot" : "Rotate"} <time>+{elapsed.toFixed(1)}s</time></h2>
            {preview ? <MapView picture={preview} art={art} panning={false} cursor="default" /> :
              <p role="status">{typeof fork === "string" && fork}</p>}
          </section>
        </div>
        <aside>
          <h2>Plan this trade</h2>
          <form onSubmit={(e) => { e.preventDefault(); void send(); }}>
            <textarea rows={3} aria-label="Simulation request" placeholder="What if we stay bot for plates?" value={text}
              onChange={(e) => setText(e.target.value)} disabled={busy} />
            <div className="sub">Only your message goes to OpenRouter. Keep replay details local.</div>
            <button className="main" disabled={!text.trim() || busy}>{busy ? "Reading…" : "Apply order"}</button>
          </form>
          {reply && <p role="status">{reply}</p>}
          <div className="trade-options">
            {(["stay", "rotate"] as const).map((key) => (
              <button key={key} disabled={busy} aria-pressed={order === key} onClick={() => { restart(); setOrder(key); setReply(""); }}>
                {key === "stay" ? "Stay bot" : "Rotate"}
              </button>
            ))}
          </div>
          <p>Blue bot + support vs Red top + jungle</p>
          {!supported(clip) && (
            <label><input type="checkbox" checked={sandbox} onChange={(e) => { restart(); setSandbox(e.target.checked); }} /> Assume 26.1 rules</label>
          )}
          <label><input type="checkbox" checked={preset} onChange={(e) => { restart(); setPreset(e.target.checked); }} /> Preset positions · restore bot turret and Herald</label>
          {preset && <p className="sub">Preset positions and objectives replace the recorded starting state on the right.</p>}
          {result && <>
            <h2>Projected · {result.end.toFixed(1)}s</h2>
            <p>Bot turret · {result.damage} damage<br />{result.plates.length} plates · Blue +{result.blueGold}g</p>
            <p>Herald · {result.contested ? "Contested, outcome open" : result.objective ? "Red +100g · 240 base XP" : "Still up"}</p>
            <p className="sub">Objective income only. XP sharing, waves earned and combat unresolved.</p>
            <div className="trade-log">
              {events.map(({ label, at }) => (
                <button key={label} onClick={() => player.seek(start + at)}>
                  {label} · +{at.toFixed(1)}s
                </button>
              ))}
            </div>
          </>}
          <details open>
            <summary>Assumptions · {sandbox ? "Hypothetical 26.1" : supported(clip) ? "26.1" : "Choose rules"}</summary>
            <p className="sub">Four players, straight lines. Herald alive, first plate damaged, wave present on arrival. Effective DPS includes defenses. Red starts when both arrive.</p>
            {fields.map(([key, label, limit]) => (
              <label key={key}>{label}
                <input type="number" min={1} max={limit} key={params[key]} defaultValue={params[key]} disabled={busy}
                  onBlur={(e) => {
                    const value = e.currentTarget.valueAsNumber;
                    if (!e.currentTarget.validity.valid || !Number.isFinite(value)) {
                      e.currentTarget.value = String(params[key]);
                      return;
                    }
                    if (value === params[key]) return;
                    restart();
                    setParams({ ...params, [key]: value });
                  }} />
              </label>
            ))}
            <button disabled={busy} onClick={() => { restart(); setParams(assumptions); }}>Reset estimates</button>
          </details>
          {replay && layers.objectives && <Timers clip={clip} second={Math.floor(player.t)} />}
          {replay && layers.feed && <Feed clip={clip} second={Math.floor(player.t)} from={start} art={art} onSeek={player.seek} />}
        </aside>
      </div>
      <Timeline player={player} clip={clip} whole />
    </main>
  );
}
