import { useEffect, useRef } from "react";

const TYPING = "input:not([type=range]), textarea, select";

/** Keys for the whole page. `find` says what a key does now, if anything. Typing and focused controls come first. */
export function useHotkeys(find: (key: string) => (() => void) | undefined): void {
  const latest = useRef(find);
  latest.current = find;
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      const el = e.target as Element;
      if (e.metaKey || e.ctrlKey || e.altKey || el.matches?.(TYPING)) return;
      if ((e.key === " " || e.key === "Enter") && el.matches?.("button:focus-visible, a:focus-visible")) return;
      if (el.matches?.(".field input") && e.key.startsWith("Arrow")) return;
      const act = latest.current(e.key.length === 1 ? e.key.toLowerCase() : e.key);
      if (!act) return;
      e.preventDefault();
      act();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
}
