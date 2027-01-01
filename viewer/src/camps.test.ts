import { scenePicture } from "./map/picture";
import { emptyScene } from "./scene";
import type { Layers } from "./map/layers";
import { describe, expect, test } from "vitest";
import type { Clip } from "./api";
import { campsAt } from "./camps";
import { CAMPS, mirrorSpot } from "./map/terrain";
import { projection } from "./map/paint";

const clip = {
  camps: { first: { blue: 90, red: 90, gromp: 102, wolves: 90, raptors: 90, krugs: 102, scuttle: 210 }, again: { blue: 300, red: 300, gromp: 135, wolves: 135, raptors: 135, krugs: 135, scuttle: 150 } },
  scuttles: [{ kind: "top", start: 220, spawns: 370 }],
} as unknown as Clip;

const at = (t: number, id: string, source: Clip = clip) => campsAt(source, t).find((c) => c.id === id)!;

function recordedCamp(view: 0 | 1 = 0) {
  const center = CAMPS.find((c) => c.id === "blue-blue")!.spot;
  const spot = view ? mirrorSpot(center) : center;
  const length = 401;
  return {
    ...clip, game: { patch: "16.1" }, view, start: 80, end: 480, events: [],
    players: [{ role: "mid" }],
    tracks: [{ u: Array(length).fill(spot.u), v: Array(length).fill(spot.v),
      source: Array(length).fill(1), alive: Array(length).fill(true) }],
    purses: [{ t: [98, 100, 150, 160, 369, 380, 382], earned: [500, 594, 696, 807, 1233, 1255, 1349] }],
  } as unknown as Clip;
}

describe("camp timers", () => {
  test("projects Riot's monster spawn locators into the viewer map frame", () => {
    const project = projection(1000, { zoom: 1, x: 0, y: 0 }).toScreen;
    for (const [id, x, y] of [
      ["blue-krugs", 8482.471, 2705.948], ["red-krugs", 6317.092, 12146.458],
      ["blue-blue", 3821.489, 7901.054], ["red-blue", 11031.729, 6990.844],
    ] as const) {
      const camp = CAMPS.find((c) => c.id === id)!;
      expect(project(camp.spot)[0]).toBeCloseTo((x + 250) / 15350 * 1000);
      expect(project(camp.spot)[1]).toBeCloseTo((1 - (y + 250) / 15350) * 1000);
      expect(mirrorSpot(mirrorSpot(camp.spot)).u).toBeCloseTo(camp.spot.u);
      expect(mirrorSpot(mirrorSpot(camp.spot)).v).toBeCloseTo(camp.spot.v);
    }
  });

  test("count down to the first spawn, then assume the camp is up", () => {
    expect(at(30, "blue-blue").left).toBe(60);
    expect(at(120, "blue-blue").left).toBeNull();
  });

  test("follow a recorded scuttle kill, on its own side of the river only", () => {
    expect(at(230, "scuttle-top")).toMatchObject({ left: 140, estimated: false });
    expect(at(230, "scuttle-bot").left).toBeNull();
    expect(at(370, "scuttle-top").left).toBeNull();
  });

  test("infer a clear by a laner and keep the timer running through a gap", () => {
    const replay = recordedCamp(1);
    replay.tracks[0].source.fill(0, 40, 170);
    expect(at(99, "blue-blue", replay).left).toBeNull();
    expect(at(100, "blue-blue", replay)).toMatchObject({ left: 300, estimated: true });
    expect(at(160, "blue-blue", replay)).toMatchObject({ left: 240, estimated: true });
    expect(at(400, "blue-blue", replay).left).toBeNull();
  });

  test("a possible clear across a recording gap leaves the camp up until a new covered clear", () => {
    const replay = recordedCamp();
    replay.tracks[0].source[99 - replay.start] = 0;
    expect(at(100, "blue-blue", replay).left).toBeNull();
    expect(at(160, "blue-blue", replay).left).toBeNull();
    expect(at(382, "blue-blue", replay)).toMatchObject({ left: 300, estimated: true });
  });

  test("skip a plausible payment when a plate was taken at the same time", () => {
    const replay = recordedCamp();
    replay.events = [{ kind: "plate", t: 100, team: "us", actor: 0, target: null, assists: [], detail: null, u: null, v: null }];
    expect(at(100, "blue-blue", replay).left).toBeNull();
  });
});

describe("replay layers in Analyze", () => {
  const scene = { ...emptyScene(), origin: { game_id: "example", start: 205, view: 0 as const } };
  const source = { ...clip, end: 300, countdowns: [{ kind: "dragon", start: 0, spawns: 280 }] };
  const layers = { camps: true, campTimers: true, objectives: true } as Layers;

  test("uses the replay time for recorded clears and pit timers, even after rewinding", () => {
    const picture = (t: number) => scenePicture(scene, [], t, layers, null, source);
    const later = picture(25);
    expect(later.camps.find((c) => c.id === "scuttle-top")?.left).toBe(140);
    expect(later.objectives).toEqual([{ pit: "dragon", kind: "dragon", left: 50 }]);
    expect(picture(0).camps.find((c) => c.id === "scuttle-top")?.left).toBe(5);
    expect(picture(75).objectives).toEqual([{ pit: "dragon", kind: "dragon", left: null }]);
    expect(picture(96).objectives).toEqual([]);
  });

  test("respects layer choices and keeps blank scenes free of recorded timers", () => {
    const hidden = scenePicture(scene, [], 0, { ...layers, campTimers: false, objectives: false }, null, source);
    expect(hidden.camps.every((c) => c.left === null)).toBe(true);
    expect(hidden.objectives).toEqual([]);
    expect(scenePicture(scene, [], 0, { ...layers, camps: false }, null, source).camps).toEqual([]);
    expect(scenePicture(emptyScene(), [], 0, layers).camps.every((c) => c.left === null)).toBe(true);
  });
});
