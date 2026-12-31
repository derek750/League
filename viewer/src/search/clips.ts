/** The part of each result's game that is shown, kept while the page is open. */
import { useEffect, useState } from "react";
import { api, type Clip, type Moment } from "../api";
import { recordingGaps } from "../playback";

const LEAD_S = 5; // shown before the play
const AFTER_S = 15; // and after it, to see how it ended
const BEFORE_S = 25; // also fetched, to know where everyone was last seen
const KEPT = 150;

export const momentId = (m: Moment): string => `${m.game.id}/${m.view}/${m.play_start}`;

/** The seconds a coach can play. */
export const shownPart = (m: Moment): { from: number; to: number } => ({
  from: Math.max(0, Math.min(m.start, m.play_start - LEAD_S)),
  to: Math.min(m.game.duration_s, Math.max(m.end, m.play_end + AFTER_S)),
});

const loaded = new Map<string, Clip>();
const loading = new Map<string, Promise<Clip>>();

/** Always as blue saw it, so the map is the real one and us is blue. */
function load(m: Moment): Promise<Clip> {
  const id = momentId(m);
  const now = loading.get(id);
  if (now) return now;
  const { from, to } = shownPart(m);
  const asked = api.clip(m.game.id, Math.max(0, from - BEFORE_S), to, 0).then((clip) => {
    loaded.set(id, clip);
    if (loaded.size > KEPT) loaded.delete(loaded.keys().next().value!);
    return clip;
  }).finally(() => loading.delete(id));
  loading.set(id, asked);
  return asked;
}

export function useClip(m: Moment | null, onProblem?: (e: unknown) => void): Clip | null {
  const id = m && momentId(m);
  const [, arrived] = useState(0);
  useEffect(() => {
    if (!m || loaded.has(momentId(m))) return;
    let current = true;
    load(m).then(() => current && arrived((n) => n + 1), (e) => current && onProblem?.(e));
    return () => { current = false; };
  }, [id]);
  return id ? loaded.get(id) ?? null : null;
}

/** Seconds when nobody was seen at all, to grey them out on the timeline. */
export const gapsIn = (clip: Clip, from: number, to: number) =>
  recordingGaps(clip).map((g) => ({ start: Math.max(g.start, from), end: Math.min(g.end, to) })).filter((g) => g.end - g.start >= 1);
