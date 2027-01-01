import type { Clip } from "../api";
import { hudAt } from "../playback";

export type Pit = { kind: "dragon" | "grubs" | "herald" | "baron"; left: number };

/** What a pit holds, and how long until it is there. Null if this patch's timers aren't known. */
export function pitAt(clip: Clip, pit: "dragon" | "baron", t: number): Pit | null {
  const of = (...kinds: string[]) => clip.countdowns.filter((c) => kinds.includes(c.kind));
  const next = (all: Clip["countdowns"]): number => Math.max(0, ...all.filter((c) => c.start <= t && t < c.spawns).map((c) => c.spawns - t));
  if (pit === "dragon") return of("dragon", "elder").length ? { kind: "dragon", left: next(of("dragon", "elder")) } : null;
  const [first, herald, baron] = ["grub", "herald", "baron"].map((kind) => of(kind));
  const hud = hudAt(clip.hud, t);
  const came = (all: Clip["countdowns"]) => all.some((c) => c.spawns <= t);
  const taken = (count: "grubs" | "heralds") => hud.us[count] + hud.them[count];
  if (first.length && !came(herald) && !(came(first) && taken("grubs") >= 3)) return { kind: "grubs", left: next(first) };
  if (herald.length && !came(baron) && !(came(herald) && taken("heralds") >= 1)) return { kind: "herald", left: next(herald) };
  return baron.length ? { kind: "baron", left: next(baron) } : null;
}
