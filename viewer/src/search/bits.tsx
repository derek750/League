/** Small parts used all over the search screen. */
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { icon } from "../map/art";
import type { Role, Team } from "../api";
import { useArt } from "./art";
import { clamp } from "./play";

const line = (d: string) => (
  <svg className="i" viewBox="0 0 20 20" aria-hidden><path d={d} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" /></svg>
);
const solid = (d: string) => <svg className="i" viewBox="0 0 20 20" aria-hidden><path d={d} fill="currentColor" /></svg>;

export const I = {
  redo: line("M12.5 4L17 7.5 12.5 11M15.5 7.5H8a4.2 4.2 0 0 0 0 8.4h3"),
  notes: line("M4 2h12v16H4zM7 6h6M7 10h6M7 14h4"),
  folder: line("M2 4h6l2 2h8v11H2zM2 9h16"),
  filter: line("M2 6h4m3 0h9M2 14h9m3 0h4M6 4h3v4H6zM11 12h3v4h-3z"),
  eye: line("M1 10Q10-2 19 10Q10 22 1 10zM13 10a3 3 0 11-6 0 3 3 0 016 0"),
  people: line("M12 7a3.5 3.5 0 11-7 0 3.5 3.5 0 017 0M2 17q0-5 6-5t6 5M15 4q5 4 0 6M16 12q3 1 3 5"),
  layers: line("M2 6l8-4 8 4-8 4zM2 10l8 4 8-4M2 14l8 4 8-4"),
  hand: line("M6 10V4a1.2 1.2 0 012.4 0v5-6a1.2 1.2 0 012.4 0v6-5a1.2 1.2 0 012.4 0v6-3a1.2 1.2 0 012.4 0v5q0 6-5 6H9q-3 0-5-4l-2-4q1-2 4 1z"),
  back: line("M12 4.5L6.5 10l5.5 5.5"), on: line("M8 4.5l5.5 5.5L8 15.5"), down: line("M5.5 8l4.5 4.5L14.5 8"),
  undo: line("M7.5 4L4 7.5 7.5 11M4.5 7.5H12a4.2 4.2 0 0 1 0 8.4H8"), bin: line("M4 6h12M8 6V3.8h4V6M5.6 6l.8 10.2h7.2L14.4 6"),
  tick: line("M4 10.5l4 4L16 6"), nope: line("M5 5l10 10M15 5L5 15"), find: line("M8.8 3.8a5 5 0 1 0 0 10 5 5 0 0 0 0-10M12.6 12.6l4 4"),
  pencil: line("M4 16l.9-3.7 8.3-8.3 2.8 2.8L7.7 15.1z"), out: line("M11 4h5v5M16 4l-7.5 7.5M8.5 5H4v11h11v-4.5"),
  full: line("M3.5 8V3.5H8M12 3.5h4.5V8M16.5 12v4.5H12M8 16.5H3.5V12"), small: line("M8 3.5V8H3.5M16.5 8H12V3.5M12 16.5V12h4.5M3.5 12H8v4.5"),
  clock: line("M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14M10 6v4.2l2.8 1.8"), watch: line("M10 5.2a6 6 0 1 0 0 12 6 6 0 0 0 0-12M10 8.2v3M8 2.6h4"),
  play: solid("M6 3.8l10.5 6.2L6 16.2z"), pause: solid("M5.2 4h3.4v12H5.2zM11.4 4h3.4v12h-3.4z"), again: line("M15.6 10a5.6 5.6 0 1 1-1.9-4.2M14.2 2.6v3.6h-3.6"),
  before: solid("M4.5 4.5h2v11h-2zM15.5 4.5v11L7.5 10z"), after: solid("M13.5 4.5h2v11h-2zM4.5 4.5v11l8-5.5z"),
  kill: line("M3 3l9.2 9.2M17 3l-9.2 9.2M4 10.7l5.3 5.3M16 10.7l-5.3 5.3M6.2 13.8L3 17M13.8 13.8L17 17"),
};

/** The label that appears when a control is pointed at, with its key. */
export const tip = (text: string, key?: string) => ({ "aria-label": text, "data-tip": text, "data-key": key });

const LETTERS: Record<string, string> = { tower: "T", inhibitor: "In", nexus: "Nx", dragon: "Dr", baron: "Ba", herald: "He", grub: "Gr", atakhan: "At" };
const ONE_COLOUR: Record<string, string> = { grub: "grubs", atakhan: "atakhan" };

/** What was killed or taken, in the taker's colour where Riot has an icon for that. */
export function Thing({ kind, team }: { kind: string; team?: Team | null }) {
  const { icons } = useArt();
  if (kind === "kill") return I.kill;
  if (!icons) return <b className="i letter">{LETTERS[kind] ?? kind[0].toUpperCase()}</b>;
  const file = kind === "nexus" ? `nexus_building_${team === "them" ? "red" : "blue"}` : ONE_COLOUR[kind] ?? `${kind}-${team === "them" ? 200 : 100}`;
  return <img className="i" src={icon(file)} alt="" />;
}

export const roleIcon = (role: Role): string => `/art/icons/role-${role}-light.svg`;

/** A pop-up label for anything with data-tip, so buttons can stay without words. */
export function Tips() {
  const [shown, setShown] = useState<LabelProps | null>(null);
  useEffect(() => {
    let soon = 0;
    const hide = () => { clearTimeout(soon); setShown(null); };
    const show = (el: HTMLElement) => {
      if (!el.isConnected) return;
      const b = el.getBoundingClientRect();
      setShown({ text: el.dataset.tip!, hotkey: el.dataset.key, x: b.left + b.width / 2, y: b.top - 7 });
    };
    const over = (e: PointerEvent) => {
      const el = e.pointerType === "touch" ? null : (e.target as Element).closest?.<HTMLElement>("[data-tip]");
      hide();
      if (el) soon = window.setTimeout(show, 280, el);
    };
    const focus = (e: FocusEvent) => {
      const el = e.target as HTMLElement;
      if (el.matches?.("[data-tip]:focus-visible")) show(el);
    };
    const events = { pointerover: over, focusin: focus, focusout: hide, pointerdown: hide, keydown: hide };
    const listeners = Object.entries(events) as [string, EventListener][];
    for (const [name, f] of listeners) window.addEventListener(name, f);
    window.addEventListener("scroll", hide, true);
    return () => {
      clearTimeout(soon);
      for (const [name, f] of listeners) window.removeEventListener(name, f);
      window.removeEventListener("scroll", hide, true);
    };
  }, []);
  return shown && <Label {...shown} />;
}

type LabelProps = { text: string; hotkey?: string; x: number; y: number };

/** The pop-up itself, above a point and kept inside the window. */
export function Label({ text, hotkey, x, y }: LabelProps) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const { width, height } = box.current!.getBoundingClientRect();
    box.current!.style.left = `${clamp(x - width / 2, 6, Math.max(6, innerWidth - width - 6))}px`;
    box.current!.style.top = `${y - height < 6 ? y + 40 : y - height}px`;
  });
  return <div id="tip" role="tooltip" ref={box}>{text}{hotkey && <kbd>{hotkey}</kbd>}</div>;
}

export type Note = { text: string; undo?: () => void };

export function Toast({ note, onGone }: { note: Note; onGone: () => void }) {
  useEffect(() => {
    const gone = setTimeout(onGone, 6000);
    return () => clearTimeout(gone);
  }, [note]);
  return <div id="toast" role="status">{note.text}{note.undo && <button onClick={note.undo}>{I.undo}Undo</button>}</div>;
}

type Option<T> = { value: T; name: string; range?: [number, number] };
const LONG_GAME_S = 2400;

/** A list to choose from, in the page's own look. Works with the keyboard like an ordinary one. */
export function Picker<T>({ label, lead, options, chosen, onChoose }: { label: string; lead?: ReactNode; options: Option<T>[]; chosen: number; onChoose: (value: T) => void }) {
  const [at, setAt] = useState<number | null>(null); // null when closed
  const box = useRef<HTMLDivElement>(null);
  const id = useId();
  const open = at !== null;
  useLayoutEffect(() => {
    if (at === null) return;
    const list = box.current?.querySelector("ul");
    const item = list?.children[at] as HTMLElement | undefined;
    if (!list || !item) return;
    if (item.offsetTop < list.scrollTop) list.scrollTop = item.offsetTop;
    else if (item.offsetTop + item.offsetHeight > list.scrollTop + list.clientHeight)
      list.scrollTop = item.offsetTop + item.offsetHeight - list.clientHeight;
  }, [at]);
  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setAt(null); };
    window.addEventListener("pointerdown", close);
    return () => window.removeEventListener("pointerdown", close);
  }, [open]);
  const choose = (i: number) => { setAt(null); onChoose(options[i].value); };
  const press = (e: React.KeyboardEvent) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) setAt(open ? (at + step + options.length) % options.length : chosen);
    else if (open && (e.key === "Home" || e.key === "End")) setAt(e.key === "Home" ? 0 : options.length - 1);
    else if (open && (e.key === "Enter" || e.key === " ")) choose(at);
    else if (open && e.key === "Escape") setAt(null);
    else { if (e.key === "Tab") setAt(null); return; }
    e.preventDefault();
    e.stopPropagation();
  };
  return (
    <div className="pick" ref={box}>
      <button type="button" role="combobox" aria-controls={open ? id : undefined} aria-haspopup="listbox" aria-expanded={open} aria-label={`${label}: ${options[chosen].name}`} aria-activedescendant={open ? `${id}-${at}` : undefined}
        onClick={() => setAt(open ? null : chosen)} onKeyDown={press}>
        {lead}<span>{options[chosen].name}</span>{I.down}
      </button>
      {open && (
        <ul id={id} role="listbox" aria-label={label}>
          {options.map((o, i) => (
            <li key={o.name} id={`${id}-${i}`} role="option" aria-selected={i === chosen} className={i === at ? "at" : ""} onMouseDown={(e) => e.preventDefault()} onPointerMove={(e) => { if (e.pointerType === "mouse") setAt(i); }} onClick={() => choose(i)}>
              {o.name}
              {o.range && <span className="range"><i style={{ left: `${(o.range[0] / LONG_GAME_S) * 100}%`, right: `${100 - (Math.min(o.range[1], LONG_GAME_S) / LONG_GAME_S) * 100}%` }} /></span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A slider that reports once it is let go, so it doesn't search at every step on the way. */
export function Slider({ value, min, max, label, onChange }: { value: number; min: number; max: number; label: string; onChange: (value: number) => void }) {
  const [held, setHeld] = useState<number | null>(null);
  const settle = () => {
    if (held !== null && held !== value) onChange(held);
    setHeld(null);
  };
  const shown = held ?? value;
  return (
    <>
      <input type="range" aria-label={label} min={min} max={max} step={1} value={shown} onChange={(e) => setHeld(Number(e.target.value))} onPointerUp={settle} onKeyUp={settle} onBlur={settle} />
      <output>{shown} s</output>
    </>
  );
}
