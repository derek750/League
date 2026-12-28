/** Undo and redo for anything that is replaced rather than changed in place. */
export type History<T> = { past: T[]; now: T; future: T[] };

const LONGEST = 200;

export const begin = <T>(now: T): History<T> => ({ past: [], now, future: [] });

export const commit = <T>(h: History<T>, now: T): History<T> => (now === h.now ? h : { past: [...h.past, h.now].slice(-LONGEST), now, future: [] });

/** Change without a new undo step, for the later parts of one drag. */
export const amend = <T>(h: History<T>, now: T): History<T> => ({ ...h, now });

export const undo = <T>(h: History<T>): History<T> =>
  h.past.length ? { past: h.past.slice(0, -1), now: h.past[h.past.length - 1], future: [h.now, ...h.future] } : h;

export const redo = <T>(h: History<T>): History<T> =>
  h.future.length ? { past: [...h.past, h.now], now: h.future[0], future: h.future.slice(1) } : h;
