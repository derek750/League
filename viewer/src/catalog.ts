import type { LibraryGame } from "./api";
import { patchName } from "./economy";

export function filterGames(games: LibraryGame[], query: string, league: string, patch: string, order: string) {
  const terms = query.trim().toLowerCase().replace(/\bpatch\s+(?=\d+\.\d+\b)/g, "").split(/\s+/).filter(Boolean);
  const matches = games.filter((g) => {
    const version = g.patch && patchName(g.patch);
    if ((league && league !== g.league) || (patch && patch !== version)) return false;
    if (!terms.length) return true;
    const names = [g.blue, g.red, g.league, g.event, g.date,
      ...g.blue_picks.concat(g.red_picks).flatMap((p) => [p.player, p.champion])].join(" ").toLowerCase();
    return terms.every((word) => /^\d+\.\d+$/.test(word) ? patchName(word) === version
      : names.includes(word));
  });
  if (order === "longest") return matches.sort((a, b) => b.duration_s - a.duration_s);
  if (order === "shortest") return matches.sort((a, b) => a.duration_s - b.duration_s);
  return matches.sort((a, b) => (order === "oldest" ? 1 : -1) * a.date.localeCompare(b.date));
}
