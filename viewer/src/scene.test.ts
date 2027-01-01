import { describe, expect, test } from "vitest";
import type { Clip } from "./api";
import { amend, begin, commit, redo, undo } from "./history";
import { addMark, addPlayer, addWard, copyClip, emptyScene, erase, followLine, holdPositions, inGap, marksAt, placePlayer, positionAt, setRole, setSeconds, stretches, toggleBuilding, otherSide } from "./scene";

const withMid = () => addPlayer(emptyScene(), "us", "mid");

describe("dotted player paths", () => {
  const path = [0, 5, 10].map((t) => ({ t, u: t / 10, v: 0.5, gap: false }));

  test("the trail ends at the champion, including after a rewind", () => {
    expect(stretches(path, 0).flat()).toEqual([path[0]]);
    expect(stretches(path, 10)).toEqual([path]);
    expect(stretches(path, 5)).toEqual([path.slice(0, 2)]);
    expect(stretches(path, 2.5)).toEqual([[path[0], { t: 2.5, u: 0.25, v: 0.5, gap: false }]]);
    expect(path).toHaveLength(3);
  });

  test("no line leads up to a late sighting or crosses a gap", () => {
    const late = [{ ...path[1], gap: true }, path[2]];
    expect(stretches(late, 4)).toEqual([]);
    expect(stretches([path[0], ...late], 4)).toEqual([[path[0]]]);
    expect(stretches([path[0], ...late], 7)).toEqual([[path[0]], [late[0], { t: 7, u: 0.7, v: 0.5, gap: false }]]);
  });
});

describe("players", () => {
  test("clearing movement keeps the first sighting and the original paths for undo", () => {
    const scene = withMid();
    const player = scene.players[0];
    const moving = placePlayer(scene, player.id, 10, { u: 0.9, v: 0.9 });
    const held = holdPositions(moving);
    expect(held.players[0].path).toEqual(player.path);
    expect(moving.players[0].path).toHaveLength(2);
  });
  test("a team has one of each role", () => {
    expect(addPlayer(withMid(), "us", "mid").players).toHaveLength(1);
    expect(addPlayer(withMid(), "them", "mid").players).toHaveLength(2);
  });
  test("placing one later makes them walk there", () => {
    let scene = withMid();
    const id = scene.players[0].id;
    scene = placePlayer(scene, id, 0, { u: 0.2, v: 0.2 });
    scene = placePlayer(scene, id, 10, { u: 0.6, v: 0.4 });
    expect(positionAt(scene.players[0].path, 5)).toEqual({ u: expect.closeTo(0.4), v: expect.closeTo(0.3) });
    expect(positionAt(scene.players[0].path, 14)).toMatchObject({ u: 0.6, v: 0.4 });
  });
  test("placing one twice at the same moment keeps the last spot, inside the map", () => {
    let scene = withMid();
    const id = scene.players[0].id;
    scene = placePlayer(placePlayer(scene, id, 0, { u: 0.2, v: 0.2 }), id, 0.1, { u: 1.4, v: -1 });
    expect(scene.players[0].path).toEqual([{ t: 0.1, u: 1, v: 0, gap: false }]);
  });
  test("a drawn line is walked at a steady speed over the whole scene", () => {
    const scene = withMid();
    // Two uneven strokes: a short one, then one three times as long.
    const walked = followLine(scene, scene.players[0].id, [{ u: 0, v: 0 }, { u: 0.1, v: 0 }, { u: 0.4, v: 0 }]);
    const path = walked.players[0].path;
    expect([path[0].t, path[path.length - 1].t]).toEqual([0, 15]);
    expect(positionAt(path, 7.5).u).toBeCloseTo(0.2);
  });
  test("a longer scene keeps the same route", () => {
    const scene = withMid();
    const id = scene.players[0].id;
    const longer = setSeconds(placePlayer(scene, id, 15, { u: 0.9, v: 0.9 }), 30);
    expect(longer.players[0].path[1]).toMatchObject({ t: 30, u: 0.9, v: 0.9 });
  });
  test("no point ends up after the end, which would drop it from the search", () => {
    const scene = withMid();
    const odd = setSeconds(placePlayer(scene, scene.players[0].id, 15, { u: 0.9, v: 0.9 }), 31); // 15 * (31 / 15) is just over 31
    expect(odd.players[0].path[1].t).toBeLessThanOrEqual(31);
  });
  test("taking a teammate's role swaps the two", () => {
    const scene = addPlayer(addPlayer(withMid(), "us", "top"), "them", "top");
    const swapped = setRole(scene, scene.players[0].id, "top");
    expect(swapped.players.map((p) => [p.team, p.role])).toEqual([["us", "top"], ["us", "mid"], ["them", "top"]]);
  });
});

test("only freehand strokes from a saved scene appear on the map", () => {
  const ink = { kind: "ink" as const, points: [[0, 0], [1, 1]] as [number, number][], text: "", start: 2, end: null };
  let scene = addMark(emptyScene(), ink);
  for (const kind of ["arrow", "circle", "text"] as const) scene = addMark(scene, { ...ink, kind });
  expect(marksAt(scene, 0)).toHaveLength(0);
  expect(marksAt(scene, 3)).toEqual([scene.marks[0]]);
  expect(scene.marks).toHaveLength(4);
});

test("the eraser takes marks and wards but never players", () => {
  let scene = addWard(withMid(), "us", "control", { u: 0.5, v: 0.5 });
  scene = addMark(scene, { kind: "ink", points: [[0, 0]], text: "", start: 5, end: null });
  expect(marksAt(scene, 4)).toHaveLength(0);
  expect(marksAt(scene, 6)).toHaveLength(1);
  for (const id of [scene.wards[0].id, scene.marks[0].id, scene.players[0].id]) scene = erase(scene, id);
  expect([scene.wards.length, scene.marks.length, scene.players.length]).toEqual([0, 0, 1]);
});

test("a building can be knocked down and put back", () => {
  const down = toggleBuilding(emptyScene(), "red-tower-bot-outer");
  expect(down.buildings_down).toEqual(["red-tower-bot-outer"]);
  expect(toggleBuilding(down, "red-tower-bot-outer").buildings_down).toEqual([]);
});

describe("copying a real moment", () => {
  const seconds = 12;
  const all = <T,>(value: T) => Array.from({ length: seconds + 1 }, () => value);
  const clip = {
    view: 1, start: 0, us: { name: "A" }, them: { name: "B" }, game: { id: "g" },
    players: [{ team: "us", role: "top", name: "x", champion: "Ahri" }, { team: "them", role: "top", name: "y", champion: "Jinx" }],
    tracks: [
      { u: all(0).map((_, t) => t / 100), v: all(0.5), source: all(1), alive: all(true), joins: all(true) },
      { u: all(null), v: all(null), source: all(0), alive: all(null), joins: all(false) },
    ],
    buildings: [{ id: "red-tower-mid-outer", down: [{ start: 1, end: null }] }, { id: "blue-tower-mid-outer", down: [{ start: 9, end: null }] }],
  } as unknown as Clip;
  const scene = copyClip(clip, 2, 12);

  test("keeps where people really were, and leaves out anyone unseen", () => {
    expect(scene.players.map((p) => p.champion)).toEqual(["Ahri"]);
    expect(scene.players[0].path.map((k) => [k.t, k.u])).toEqual([[0, 0.02], [5, 0.07], [10, 0.12]]);
  });
  test("never walks anyone across a gap", () => {
    // Seen until 4 s, then nowhere until they turn up across the map at 9 s.
    const seen = (t: number) => t <= 4 || t >= 9;
    const track = {
      u: all(0).map((_, t) => (!seen(t) ? null : t <= 4 ? 0.1 : 0.9)), v: all(0).map((_, t) => (seen(t) ? 0.5 : null)),
      source: all(0).map((_, t) => (seen(t) ? 1 : 0)), alive: all(0).map((_, t) => (seen(t) ? true : null)), joins: all(0).map((_, t) => t < 4 || t >= 9),
    };
    const [{ path }] = copyClip({ ...clip, tracks: [track, clip.tracks[1]] } as Clip, 0, 12).players;
    expect([3, 4, 6, 8.9, 9].map((t) => positionAt(path, t).u)).toEqual([0.1, 0.1, 0.1, 0.1, 0.9]);
    expect([3, 6, 10].map((t) => inGap(path, t))).toEqual([false, true, false]);
    expect(stretches(path, 12).map((part) => [part[0].t, part[part.length - 1].t])).toEqual([[0, 4], [9, 12]]);
  });
  test("remembers where it came from, and shows us as blue", () => {
    expect(scene.origin).toEqual({ game_id: "g", start: 2, view: 1 });
    expect(scene.buildings_down).toEqual(["blue-tower-mid-outer"]);
  });
});

test("a whole drag is one undo step", () => {
  const dragged = amend(amend(commit(begin("start"), "a"), "b"), "c");
  expect(undo(dragged).now).toBe("start");
  expect(redo(undo(dragged)).now).toBe("c");
  expect(commit(undo(dragged), "new").future).toEqual([]);
});

describe("otherSide", () => {
  test("swaps the teams and reflects the paths, and twice gives the scene back", () => {
    const scene = addPlayer(emptyScene(), "us", "top");
    const turned = otherSide(scene);
    const [a, b] = [scene.players[0].path[0], turned.players[0].path[0]];
    expect(turned.players[0].team).toBe("them");
    expect([b.u, b.v]).toEqual([1 - a.v, 1 - a.u]);
    expect(otherSide(turned).players[0].path[0].u).toBeCloseTo(a.u);
  });
});

test("assigning a role swaps only one player in a saved roster with duplicate roles", () => {
  const scene = withMid();
  const [mid] = scene.players;
  const extra = { ...mid, id: "extra" };
  const unassigned = { ...mid, id: "unassigned", role: null };
  const next = setRole({ ...scene, players: [mid, extra, unassigned] }, unassigned.id, "mid");
  expect(next.players).toEqual([{ ...mid, role: null }, extra, { ...unassigned, role: "mid" }]);
});
