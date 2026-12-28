/**
 * Where the jungle camps are, as the real sides see them.
 * A mirrored clip reflects all of it, the same way the server reflects the players.
 */
import type { Spot } from "../playback";

const spot = (u: number, v: number): Spot => ({ u, v });

export const mirrorSpot = ({ u, v }: Spot): Spot => ({ u: 1 - v, v: 1 - u });

export type CampKind = "blue" | "red" | "gromp" | "wolves" | "raptors" | "krugs" | "scuttle";
export type Camp = { id: string; kind: CampKind; spot: Spot };

// In map units, turned into shares of our square frame: (units + 250) / 15350.
const camp = (id: string, kind: CampKind, x: number, y: number): Camp => ({ id, kind, spot: spot((x + 250) / 15350, (y + 250) / 15350) });

export const CAMPS: Camp[] = [
  camp("blue-blue", "blue", 3820, 7920),
  camp("blue-gromp", "gromp", 2110, 8450),
  camp("blue-wolves", "wolves", 3780, 6500),
  camp("blue-raptors", "raptors", 6970, 5460),
  camp("blue-red", "red", 7760, 4000),
  camp("blue-krugs", "krugs", 8390, 2700),
  camp("red-blue", "blue", 11000, 6990),
  camp("red-gromp", "gromp", 12700, 6440),
  camp("red-wolves", "wolves", 11050, 8300),
  camp("red-raptors", "raptors", 7840, 9470),
  camp("red-red", "red", 7100, 10900),
  camp("red-krugs", "krugs", 6300, 12150),
  camp("scuttle-top", "scuttle", 4400, 9600),
  camp("scuttle-bot", "scuttle", 10500, 5170),
];
