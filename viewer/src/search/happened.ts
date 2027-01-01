/** What happened in a result, as icons on its card and its timeline. */
import type { Clip, Team } from "../api";
import { clamp } from "./play";

const SHOWN = ["kill", "tower", "inhibitor", "nexus", "dragon", "baron", "herald", "grub", "atakhan"];
const SAME = 0.022; // events this close on the timeline become one icon with a number
const APART = 0.045; // and different ones are nudged this far apart

export type Happened = { kind: string; team: Team | null; count: number };
export type Mark = Happened & { t: number; at: number };

const within = (clip: Clip, from: number, to: number) => clip.events.filter((e) => SHOWN.includes(e.kind) && e.t >= from && e.t <= to);

/** Counts for a card: kills first, then what was taken. */
export function summary(clip: Clip, from: number, to: number): Happened[] {
  const groups: Happened[] = [];
  for (const e of within(clip, from, to)) {
    const group = groups.find((g) => g.kind === e.kind && g.team === e.team);
    if (group) group.count++;
    else groups.push({ kind: e.kind, team: e.team, count: 1 });
  }
  return groups.sort((a, b) => Number(b.kind === "kill") - Number(a.kind === "kill"));
}

/** Icons along the timeline, never on top of each other. `at` is a share of its width, `t` the first event's time. */
export function timeline(clip: Clip, from: number, to: number): Mark[] {
  const marks: Mark[] = [];
  for (const e of within(clip, from, to)) {
    const at = (e.t - from) / Math.max(1, to - from);
    const last = marks.findLast((m) => m.kind === e.kind && m.team === e.team);
    if (last && at - last.at <= SAME * last.count) last.count++;
    else marks.push({ kind: e.kind, team: e.team, count: 1, t: e.t, at });
  }
  for (const [i, m] of marks.entries()) m.at = Math.max(m.at, i ? marks[i - 1].at + APART : 0.015);
  let end = 0.985; // the last ones may have been pushed past the end
  for (const m of [...marks].reverse()) {
    m.at = clamp(m.at, 0, end);
    end = m.at - APART;
  }
  return marks;
}

const NAME: Record<string, [one: string, more: string]> = {
  kill: ["Kill", "kills"], tower: ["Tower taken", "towers taken"], inhibitor: ["Inhibitor taken", "inhibitors taken"], nexus: ["Game over", ""], dragon: ["Dragon taken", "dragons taken"],
  baron: ["Baron taken", "Barons taken"], herald: ["Herald taken", "Heralds taken"], grub: ["Voidgrub taken", "Voidgrubs taken"], atakhan: ["Atakhan taken", ""],
};
export const inWords = ({ kind, count }: Happened): string => (count > 1 ? `${count} ${NAME[kind][1]}` : NAME[kind][0]);
