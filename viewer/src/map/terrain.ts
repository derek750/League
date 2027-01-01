/**
 * Where the jungle camps are, as the real sides see them.
 * A mirrored clip reflects all of it, the same way the server reflects the players.
 */
import type { Spot } from "../playback";

const spot = (u: number, v: number): Spot => ({ u, v });

export const mirrorSpot = ({ u, v }: Spot): Spot => ({ u: 1 - v, v: 1 - u });

export type CampKind = "blue" | "red" | "gromp" | "wolves" | "raptors" | "krugs" | "scuttle";
export type Camp = { id: string; kind: CampKind; spot: Spot };

// The middle of each camp's clearing on the map picture, and the scuttles in the river.
// Krug centres are aligned to the detailed Rift render, inside the alcoves rather than on the adjoining path.
// In map units, turned into shares of our square frame: (units + 250) / 15350.
const camp = (id: string, kind: CampKind, x: number, y: number): Camp => ({ id, kind, spot: spot((x + 250) / 15350, (y + 250) / 15350) });

export const CAMPS: Camp[] = [
  camp("blue-blue", "blue", 3670, 7980),
  camp("blue-gromp", "gromp", 2150, 8480),
  camp("blue-wolves", "wolves", 3670, 6460),
  camp("blue-raptors", "raptors", 7020, 5200),
  camp("blue-red", "red", 7730, 3820),
  camp("blue-krugs", "krugs", 7050, 2100),
  camp("red-blue", "blue", 11090, 6830),
  camp("red-gromp", "gromp", 12630, 6370),
  camp("red-wolves", "wolves", 11120, 8400),
  camp("red-raptors", "raptors", 7760, 9660),
  camp("red-red", "red", 7070, 11040),
  camp("red-krugs", "krugs", 7950, 12400),
  camp("scuttle-top", "scuttle", 4400, 9600),
  camp("scuttle-bot", "scuttle", 10500, 5170),
];
