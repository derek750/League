/** The map: drawing on it, and watching a result on it. The wheel zooms, towards the pointer. */
import { memo, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as Pointer } from "react";
import type { Building, Clip, Role, Scene, Team } from "../api";
import { clock, type Spot } from "../playback";
import { I, Label, tip } from "./bits";
import { corner, Dot, Drawing, Figures, pointedAt } from "./figures";
import { clamp, SEATS, setRoute, type Box } from "./play";
import { Ground, Standing } from "./scenery";

const WHOLE: Box = [0, 0, 1000];
const CLOSEST = 220;
const PIN = 0.027; // how close to a pin counts as on it
const STEP = 0.008; // a line gets a new point this often
const ON_PHONE = "(max-width: 900px)";

export type Drawer = {
  scene: Scene; current: string; hint: boolean;
  onPick: (id: string) => void; onDraw: (scene: Scene, id: string) => void; onRemove: (id: string) => void;
};
export type Watcher = {
  clip: Clip | null; t: number; from: number; lit: Set<number>; life: number;
  names: boolean; hot: number | null; turned: boolean; ghost: Scene | null; full: boolean;
  onHot: (slot: number | null) => void; onPress: () => void; onFull: () => void;
};
type Props = { buildings: Building[]; draw: Drawer; watch: Watcher | null; pointed: React.RefObject<string | null> };

const Hint = () => (
  <g className="hint">
    <path pathLength="1" d="M300 610C380 560 430 610 500 560S610 500 660 520" fill="none" stroke="#f0e6d2" strokeWidth="7" strokeLinecap="round" />
    <circle r="17" fill="#f0e6d2" stroke="#010a13" strokeWidth="5" />
    <text x="490" y="655" fontSize="30" fill="#f0e6d2" stroke="#010a13" strokeWidth="8" paintOrder="stroke">Drag to draw</text>
  </g>
);

const apart = (a: Spot, b: Spot): number => Math.hypot(a.u - b.u, a.v - b.v);

type Stroke = { id: string; hit: boolean; line: Spot[]; from: Spot; moved: boolean };
type Pan = { x: number; y: number; box: Box; moved: boolean };

export const Board = memo(function Board({ buildings, draw, watch, pointed }: Props) {
  const svg = useRef<SVGSVGElement>(null);
  const [box, setBox] = useState<Box>(WHOLE);
  const [grow, setGrow] = useState(1); // pins keep a readable size on a small map
  const [stroke, setStroke] = useState<Stroke | null>(null);
  const [spot, setSpot] = useState<Spot | null>(null); // where the mouse is
  const [says, setSays] = useState<{ text: string; x: number; y: number } | null>(null);
  const pan = useRef<Pan | null>(null);
  const k = (box[2] / 1000) * grow;
  const { scene, current } = draw;
  const watching = watch !== null;
  const shownClip = watch?.clip?.game.id;

  useEffect(() => { setBox(WHOLE); setStroke(null); setSpot(null); setSays(null); }, [watching, shownClip, watch?.from]);

  useLayoutEffect(() => {
    const el = svg.current!;
    const measure = () => setGrow(clamp(620 / Math.max(1, el.clientWidth), 0.9, 1.7));
    const watcher = new ResizeObserver(measure);
    measure();
    watcher.observe(el);
    return () => watcher.disconnect();
  }, []);

  const full = watch?.full ?? false;
  useEffect(() => {
    const el = svg.current!;
    const wheel = (e: WheelEvent) => {
      if (matchMedia(ON_PHONE).matches && !e.ctrlKey && !full) return; // the page itself scrolls there
      e.preventDefault();
      const [x, y] = within(e, el);
      setBox(([left, top, width]) => {
        const next = clamp(width * Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.0016)), CLOSEST, 1000);
        return [clamp(left + x * (width - next), 0, 1000 - next), clamp(top + y * (width - next), 0, 1000 - next), next];
      });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [full]);

  const spotOf = (e: Pointer): Spot => {
    const [x, y] = within(e, svg.current!);
    return { u: (box[0] + x * box[2]) / 1000, v: 1 - (box[1] + y * box[2]) / 1000 };
  };
  const nearPin = (at: Spot, reach = PIN): string | null =>
    scene.players.map((p) => ({ id: p.id, far: apart(at, p.path[p.path.length - 1]) })).filter((p) => p.far < reach * k).sort((a, b) => a.far - b.far)[0]?.id ?? null;
  /** The small remove button belongs to the chosen pin, or the one being pointed at. */
  const onRemove = (at: Spot): string | null =>
    [current, nearPin(at, 0.06)].find((id) => {
      const c = id && corner(scene, id, k);
      return c && apart(at, { u: c[0] / 1000, v: 1 - c[1] / 1000 }) < 0.017 * k;
    }) ?? null;

  const over = watching || stroke || !spot ? null : onRemove(spot) ?? nearPin(spot);
  pointed.current = over;

  const down = (e: Pointer) => {
    if (e.button) return;
    try { svg.current!.setPointerCapture(e.pointerId); } catch { /* a pointer that is already gone */ }
    if (watch) { pan.current = { x: e.clientX, y: e.clientY, box, moved: false }; return; }
    const at = spotOf(e);
    const gone = onRemove(at);
    if (gone) { setSpot(null); return draw.onRemove(gone); }
    const hit = nearPin(at);
    if (hit) draw.onPick(hit);
    setStroke({ id: hit ?? current, hit: hit !== null, line: hit ? scene.players.find((p) => p.id === hit)!.path : [at], from: at, moved: false });
  };

  const move = (e: Pointer) => {
    if (pan.current) {
      const { x, y, box: was } = pan.current;
      const [dx, dy] = [e.clientX - x, e.clientY - y];
      if (Math.hypot(dx, dy) > 5) pan.current.moved = true;
      const width = svg.current!.clientWidth;
      return setBox([clamp(was[0] - (dx / width) * was[2], 0, 1000 - was[2]), clamp(was[1] - (dy / width) * was[2], 0, 1000 - was[2]), was[2]]);
    }
    const at = spotOf(e);
    if (watch) {
      if (!watch.clip || e.pointerType === "touch") return;
      const found = pointedAt(watch.clip, at, watch.t, watch.life, 0.016 * k, watch.turned);
      if (watch.hot !== (found?.slot ?? null)) watch.onHot(found?.slot ?? null);
      const who = found && watch.clip.players[found.slot];
      setSays(who ? { text: found.t === watch.t ? `${who.name}, ${who.champion}` : `${who.name} at ${clock(found.t)}`, x: e.clientX, y: e.clientY - 14 } : null);
      return;
    }
    if (e.pointerType !== "touch") setSpot(at);
    if (!stroke || apart(at, stroke.moved ? stroke.line[stroke.line.length - 1] : stroke.from) < STEP * k) return;
    setStroke({ ...stroke, moved: true, line: [...stroke.line, at] });
  };

  const up = () => {
    if (pan.current) {
      const { moved } = pan.current;
      pan.current = null;
      if (!moved) watch?.onPress();
      return;
    }
    if (!stroke) return;
    setStroke(null);
    if (stroke.hit && !stroke.moved) return; // only picked it
    draw.onDraw(setRoute(scene, stroke.id, stroke.moved ? stroke.line : [stroke.line[0]]), stroke.id);
  };

  const leave = () => { setSpot(null); setSays(null); if (watch?.hot != null) watch.onHot(null); };

  const seat = SEATS.find((s) => s.id === current) ?? scene.players.find((p) => p.id === current);
  const drawing = stroke ? setRoute(scene, stroke.id, stroke.line) : scene;
  const reflect = watch?.clip?.view === 1 && !watch.turned;
  const view = `${box[0]} ${box[1]} ${box[2]} ${box[2]}`;
  return (
    <div className={`board ${watching ? "" : "draw"} ${box[2] < 999 ? "close" : ""}`}>
      <div className="frame">
        <svg id="ground" viewBox={view} aria-hidden>
          <Scenery reflect={reflect} clip={watch?.clip ?? null} buildings={buildings} t={watch ? Math.floor(watch.t) : 0} turned={watch?.turned ?? false} />
        </svg>
        <svg
          id="pic" ref={svg} viewBox={view} role="img" aria-label={watching ? "The moment, playing on the map" : "Draw the play here"} style={{ cursor: over ? "pointer" : undefined }}
          onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={leave} onPointerCancel={() => { pan.current = null; setStroke(null); }}
          onDoubleClick={() => watch?.onFull()}
          onContextMenu={(e) => {
            const id = watching ? null : nearPin(spotOf(e as unknown as Pointer));
            if (id) { e.preventDefault(); draw.onRemove(id); }
          }}
        >
          {watch ? watch.clip && (
            <Figures clip={watch.clip} t={watch.t} k={k} lit={watch.lit} from={watch.clip.start} life={watch.life} watching names={watch.names} hot={watch.hot} turned={watch.turned} ghost={watch.ghost} />
          ) : (
            <>
              {draw.hint && !drawing.players.length && <Hint />}
              <Drawing scene={drawing} k={k} current={current} off={stroke ? null : over ?? (scene.players.some((p) => p.id === current) ? current : null)} />
              {spot && !stroke && !over && seat && <Dot spot={spot} team={seat.team as Team} role={seat.role as Role | null} r={21 * k} opacity={0.6} />}
            </>
          )}
        </svg>
        {box[2] < 999 && <button id="whole" className="icon" {...tip("Whole map")} onClick={() => setBox(WHOLE)}>{I.small}</button>}
      </div>
      {says && <Label {...says} />}
    </div>
  );
});

const Scenery = memo(({ reflect, ...rest }: { reflect: boolean; clip: Clip | null; buildings: Building[]; t: number; turned: boolean }) => (
  <><Ground big reflected={reflect} shade={0.3} /><Standing {...rest} timers /></>
));

function within(e: { clientX: number; clientY: number }, el: Element): [number, number] {
  const b = el.getBoundingClientRect();
  return [clamp((e.clientX - b.left) / b.width, 0, 1), clamp((e.clientY - b.top) / b.height, 0, 1)];
}
