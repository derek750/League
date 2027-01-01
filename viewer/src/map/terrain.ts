/**
 * Where the jungle camps are, as the real sides see them.
 * A mirrored clip reflects all of it, the same way the server reflects the players.
 */
import type { Spot } from "../playback";

const spot = (u: number, v: number): Spot => ({ u, v });

export const mirrorSpot = ({ u, v }: Spot): Spot => ({ u: 1 - v, v: 1 - u });

export type CampKind = "blue" | "red" | "gromp" | "wolves" | "raptors" | "krugs" | "scuttle";
export type Camp = { id: string; kind: CampKind; spot: Spot };

// Primary monster spawn locators from Riot's Map11 MapLocator data (CommunityDragon 16.9 map11.bin).
// OwlBear = Gromp, Vultures = Raptors, Golems = Krugs. Both rendering and inference use these points.
// In map units, turned into shares of our square frame: (units + 250) / 15350.
const camp = (id: string, kind: CampKind, x: number, y: number): Camp => ({ id, kind, spot: spot((x + 250) / 15350, (y + 250) / 15350) });

export const CAMPS: Camp[] = [
  camp("blue-blue", "blue", 3821.489, 7901.054), // OrderBlueBuff1
  camp("blue-gromp", "gromp", 2110.628, 8450.984), // OrderOwlBear
  camp("blue-wolves", "wolves", 3780.628, 6443.984), // OrderWolves1
  camp("blue-raptors", "raptors", 6936.323, 5419.296), // Centre of OrderVultures1–6
  camp("blue-red", "red", 7765.244, 4020.187), // OrderRedBuff1
  camp("blue-krugs", "krugs", 8482.471, 2705.948), // OrderGolems1
  camp("red-blue", "blue", 11031.729, 6990.844), // ChaosBlueBuff1
  camp("red-gromp", "gromp", 12703.629, 6443.984), // ChaosOwlBear
  camp("red-wolves", "wolves", 11008.152, 8387.408), // ChaosWolves1
  camp("red-raptors", "raptors", 7867.806, 9556.968), // Centre of ChaosVultures1–6
  camp("red-red", "red", 7101.869, 10900.547), // ChaosRedBuff1
  camp("red-krugs", "krugs", 6317.092, 12146.458), // ChaosGolems1
  camp("scuttle-top", "scuttle", 4400.000, 9600.000), // BaronEelCamp
  camp("scuttle-bot", "scuttle", 10500.000, 5170.000), // DragonEelCamp
];
