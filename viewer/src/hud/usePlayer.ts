import { useEffect, useMemo, useState } from "react";

export const SPEEDS = [0.5, 1, 2, 4, 8, 16];

export type Player = {
  t: number; from: number; to: number; playing: boolean; speed: number;
  toggle: () => void; play: (from: number) => void; seek: (t: number) => void; step: (seconds: number) => void; setSpeed: (speed: number) => void;
};

/** A clock that runs between two times. It stops at the end, and starts over if played again. */
export function usePlayer(from: number, to: number): Player {
  const [t, setT] = useState(from);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const now = Math.min(to, Math.max(from, t));

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let frame = requestAnimationFrame(function tick(at) {
      const passed = ((at - last) / 1000) * speed;
      last = at;
      setT((old) => Math.min(to, Math.max(from, old) + Math.max(0, passed)));
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing, speed, from, to]);

  useEffect(() => {
    if (playing && now >= to) setPlaying(false);
  }, [playing, now, to]);

  return useMemo(() => {
    const seek = (at: number) => setT(Math.min(to, Math.max(from, at)));
    return {
      t: now, from, to, playing, speed, seek, setSpeed,
      step: (seconds: number) => seek(Math.round(now) + seconds),
      play: (at: number) => {
        seek(at);
        setPlaying(true);
      },
      toggle: () => {
        if (!playing && now >= to) setT(from);
        setPlaying(!playing);
      },
    };
  }, [now, from, to, playing, speed]);
}
