/** Shared visual tokens for the front-page map and focused replay. Sizes use a 1000px map. */
import type { Building, Team } from "../api";

export const TEAM_COLOURS: Record<Team, string> = { us: "#2fc4f0", them: "#ff5458" };
export const STRUCTURE_SIZE: Record<Building["kind"], number> = { tower: 38, inhibitor: 36, nexus: 54 };
export const PIT_SPOTS = { dragon: { u: 0.659, v: 0.304 }, baron: { u: 0.342, v: 0.698 } };
export const MAP_SHADE = 0.3;
export const structureIcon = (kind: Building["kind"], team: Team): string => kind === "tower"
  ? `tower-${team === "us" ? 1 : 2}00`
  : `${kind}_building_${team === "us" ? "blue" : "red"}`;
