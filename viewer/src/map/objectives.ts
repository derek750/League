import type { Clip } from "../api";
import { pitsAt } from "../playback";

export type Pit = { kind: "dragon" | "elder" | "grubs" | "herald" | "baron"; left: number };

/** Front-page presentation of the shared replay objective state. */
export function pitAt(clip: Clip, pit: "dragon" | "baron", t: number): Pit | null {
  const marker = pitsAt(clip, t).find((m) => m.pit === pit);
  if (!marker) return null;
  return { kind: (marker.kind === "grub" ? "grubs" : marker.kind) as Pit["kind"], left: marker.left ?? 0 };
}
