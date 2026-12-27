import { expect, test } from "vitest";
import type { Building, Scene } from "./api";
import type { Gesture } from "./map/MapView";
import type { Spot } from "./playback";
import { addPlayer, emptyScene, placePlayer } from "./scene";
import { drawnAt, playerAt, use, type Tool } from "./tools";

const REACH = 0.03;
const ALL = { marks: true, wards: true };
const TOWER = { id: "red-tower-mid-outer", u: 0.7, v: 0.7 } as Building;

function scene(): Scene {
  const s = addPlayer(emptyScene(), "us", "mid");
  return placePlayer(s, s.players[0].id, 0, { u: 0.5, v: 0.5 });
}

/** Press, drag through every spot, and let go. */
function drag(tool: Tool, before: Scene, spots: Spot[], t = 0): Scene {
  const player = playerAt(before, t, spots[0], REACH);
  let after = before;
  const line: Spot[] = [];
  spots.forEach((spot, i) => {
    line.push(spot);
    const g: Gesture = { spot, reach: REACH, start: i === 0, end: i === spots.length - 1 };
    const next = use(tool, { player, line, before }, g, { t, buildings: [TOWER], team: "us", control: false, stay: 5, shown: ALL });
    if (next !== before) after = next;
  });
  return after;
}

test("dragging a player later in the scene gives them somewhere to walk to", () => {
  const moved = drag("move", scene(), [{ u: 0.51, v: 0.5 }, { u: 0.8, v: 0.3 }], 10);
  expect(moved.players[0].path).toMatchObject([{ t: 0, u: 0.5, v: 0.5 }, { t: 10, u: 0.8, v: 0.3 }]);
});

test("clicking a building with the move tool knocks it down, but clicking a player does nothing", () => {
  expect(drag("move", scene(), [TOWER, TOWER]).buildings_down).toEqual([TOWER.id]);
  expect(drag("move", scene(), [{ u: 0.5, v: 0.5 }]).players).toEqual([expect.objectContaining({ path: [{ t: 0, u: 0.5, v: 0.5, gap: false }] })]);
});

test("a path starts at the player and lasts the whole scene", () => {
  const { path } = drag("path", scene(), [{ u: 0.5, v: 0.5 }, { u: 0.6, v: 0.5 }, { u: 0.9, v: 0.5 }]).players[0];
  expect([path[0], path[path.length - 1]]).toMatchObject([{ t: 0, u: 0.5, v: 0.5 }, { t: 15, u: 0.9, v: 0.5 }]);
});

test("the eraser finds the drawing under it", () => {
  const drawn = drag("arrow", scene(), [{ u: 0.1, v: 0.1 }, { u: 0.3, v: 0.1 }]);
  expect(drawnAt(drawn, 0, { u: 0.2, v: 0.11 }, REACH, ALL)).toBe(drawn.marks[0].id);
  expect(drawnAt(drawn, 0, { u: 0.2, v: 0.11 }, REACH, { ...ALL, marks: false })).toBeNull(); // never what is switched off
  expect(drag("erase", drawn, [{ u: 0.2, v: 0.3 }]).marks).toHaveLength(1);
  expect(drag("erase", drawn, [{ u: 0.2, v: 0.1 }]).marks).toHaveLength(0);
});

test("a drawing goes away when its time is up", () => {
  expect(drag("arrow", scene(), [{ u: 0.1, v: 0.1 }, { u: 0.3, v: 0.1 }], 4).marks[0]).toMatchObject({ start: 4, end: 9 });
});

test("a click with the arrow tool leaves nothing behind", () => {
  expect(drag("arrow", scene(), [{ u: 0.1, v: 0.1 }, { u: 0.1, v: 0.1 }]).marks).toHaveLength(0);
});
