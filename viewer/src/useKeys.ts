import { useEffect } from "react";
import type { Player } from "./hud/usePlayer";

const TYPING = "input:not([type=range]):not([type=checkbox]), textarea, select";

/** Keys for playback, plus any others the view adds. Ignored while typing. */
export function useKeys(player: Player | null, others?: (e: KeyboardEvent) => boolean): void {
  useEffect(() => {
    if (!player) return;
    const press = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest?.(TYPING)) return;
      if (e.key === " " && (e.target as HTMLElement).closest?.(".sync-toggle, .track-caption")) return;
      if (others?.(e)) return e.preventDefault();
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === " ") player.toggle();
      else if (e.key === "ArrowLeft") player.step(e.shiftKey ? -10 : -1);
      else if (e.key === "ArrowRight") player.step(e.shiftKey ? 10 : 1);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, [player, others]);
}
