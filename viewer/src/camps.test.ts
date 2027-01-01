import { scenePicture } from "./map/picture";
import { emptyScene } from "./scene";
import type { Layers } from "./map/layers";
import { describe, expect, test } from "vitest";
import type { Clip } from "./api";
import { campCountdown, campVisible, campsAt } from "./camps";
import { CAMPS, mirrorSpot } from "./map/terrain";
import { paint, projection } from "./map/paint";
import type { Picture } from "./map/picture";

const clip = {
  camps: { first: { blue: 90, red: 90, gromp: 102, wolves: 90, raptors: 90, krugs: 102, scuttle: 210 }, again: { blue: 300, red: 300, gromp: 135, wolves: 135, raptors: 135, krugs: 135, scuttle: 150 } },
  scuttles: [{ kind: "top", start: 220, spawns: 370 }],
} as unknown as Clip;

const at = (t: number, id: string, source: Clip = clip) => campsAt(source, t).find((c) => c.id === id)!;

/** Capture actual canvas calls, not just the visibility helper's return value. */
function renderedCamp(source: Clip, t: number, id: string, searchStyle: boolean, timers = true) {
  const camp = campsAt(source, t, timers).find((c) => c.id === id)!;
  const [x, y] = projection(1000, { zoom: 1, x: 0, y: 0 }).toScreen(camp.spot);
  const calls: { method: string; args: unknown[] }[] = [];
  const context = new Proxy({}, { get: (_, method) => (...args: unknown[]) => {
    calls.push({ method: String(method), args });
    if (method === "measureText") return { width: 40 };
  } }) as CanvasRenderingContext2D;
  const picture: Picture = { bodies: [], routes: [], buildings: [], objectives: [], waves: [], wards: [], marks: [], grid: false, names: false, mirrored: false, camps: [camp], vision: null };
  paint(context, 1000, { zoom: 1, x: 0, y: 0 }, picture, false, () => {}, false, searchStyle);
  return {
    dots: calls.filter((c) => c.method === "arc" && c.args[0] === x && c.args[1] === y).length,
    text: calls.filter((c) => c.method === "fillText").map((c) => c.args[0]),
  };
}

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

  test("shows numbers only in the final 15 seconds, including first spawn and scuttle", () => {
    expect(campCountdown(at(30, "blue-blue"))).toBeNull();
    expect(campCountdown(at(74, "blue-blue"))).toBeNull();
    expect(campCountdown(at(75, "blue-blue"))).toBe(15);
    expect(campCountdown(at(89, "blue-blue"))).toBe(1);
    expect(campCountdown(at(90, "blue-blue"))).toBeNull();
    expect(campCountdown(at(230, "scuttle-top"))).toBeNull();
    expect(campCountdown(at(355, "scuttle-top"))).toBe(15);
    expect(campCountdown(at(370, "scuttle-top"))).toBeNull();
  });

  test("a taken camp disappears, reveals its final countdown, then reappears at respawn", () => {
    const replay = recordedCamp();
    expect(campVisible(at(99, "blue-blue", replay))).toBe(true);
    expect(campVisible(at(100, "blue-blue", replay))).toBe(false);
    expect(campVisible(at(384, "blue-blue", replay))).toBe(false);
    expect(campVisible(at(385, "blue-blue", replay))).toBe(true);
    expect(campCountdown(at(385, "blue-blue", replay))).toBe(15);
    expect(campVisible(at(400, "blue-blue", replay))).toBe(true);
    const hiddenTimer = campsAt(replay, 160, false).find((c) => c.id === "blue-blue")!;
    expect(hiddenTimer.left).toBeNull();
    expect(campVisible(hiddenTimer)).toBe(false);
    expect(campVisible(at(99, "blue-blue", replay))).toBe(true);
  });

  const groups = { blue: [90], red: [90], gromp: [80], wolves: [15, 55, 15], raptors: [8, 8, 35, 8, 8, 8], krugs: [15, 14, 10, 14, 14, 14, 14, 14] };
  function clearGroup(id: string, rewards: number[], view: 0 | 1 = 0) {
    const camp = CAMPS.find((c) => c.id === id)!;
    const spot = view ? mirrorSpot(camp.spot) : camp.spot;
    const t = [180, ...rewards.map((_, i) => 182 + i * 2)];
    let sum = 500;
    const earned = [sum, ...rewards.map((gold, i) => { sum += gold; return Math.round(sum + (t[i + 1] - 180) * 2.04); })];
    return {
      ...clip, game: { patch: "16.1" }, view, start: 160, end: 600, events: [],
      players: [{ role: "mid" }],
      tracks: [{ u: Array(441).fill(spot.u), v: Array(441).fill(spot.v), source: Array(441).fill(1), alive: Array(441).fill(true) }],
      purses: [{ t, earned }],
    } as unknown as Clip;
  }

  for (const [kind, rewards] of Object.entries(groups)) {
    for (const side of ["blue", "red"]) {
      test(`detects a complete ${side} ${kind} clear and uses its supplied respawn rule`, () => {
        const id = `${side}-${kind}`;
        const replay = clearGroup(id, rewards, side === "red" ? 1 : 0);
        const cleared = replay.purses![0].t.at(-1)!;
        const again = replay.camps!.again[kind];
        expect(at(cleared, id, replay)).toMatchObject({ left: again, estimated: true });
        expect(campCountdown(at(cleared, id, replay))).toBeNull();
        expect(campCountdown(at(cleared + again - 16, id, replay))).toBeNull();
        expect(campCountdown(at(cleared + again - 15, id, replay))).toBe(15);
        expect(campCountdown(at(cleared + again, id, replay))).toBeNull();
        for (const styled of [false, true]) {
          expect(renderedCamp(replay, cleared - 1, id, styled).dots).toBe(1);
          expect(renderedCamp(replay, cleared, id, styled)).toEqual({ dots: 0, text: [] });
          expect(renderedCamp(replay, cleared + again - 16, id, styled)).toEqual({ dots: 0, text: [] });
          expect(renderedCamp(replay, cleared + again - 15, id, styled)).toEqual({ dots: 0, text: ["~0:15"] });
          expect(renderedCamp(replay, cleared + again, id, styled).dots).toBe(1);
          expect(renderedCamp(replay, cleared + 1, id, styled, false)).toEqual({ dots: 0, text: [] });
        }
      });
    }
  }

  for (const view of [0, 1] as const) {
    test(`a pulled camp disappears beyond 900 units in view ${view}`, () => {
      const replay = clearGroup("blue-wolves", groups.wolves, view);
      replay.game.patch = view ? "25.19" : "26.1";
      replay.players[0].role = "jungle";
      const track = replay.tracks[0];
      const axis = view ? track.v : track.u;
      axis.fill(axis[0]! + (view ? 1 : -1) * 1300 / 15350, 24);
      expect(renderedCamp(replay, 186, "blue-wolves", true)).toEqual({ dots: 0, text: [] });
      expect(at(306, "blue-wolves", replay).left).toBe(15);
      expect(at(321, "blue-wolves", replay).down).toBe(false);
    });
  }

  function lateBuffReward() {
    const replay = clearGroup("blue-blue", []);
    replay.start = 60;
    replay.end = 500;
    replay.players[0].role = "jungle";
    replay.camps = { ...clip.camps!, first: { ...clip.camps!.first, blue: 55, gromp: 67 } };
    const gromp = CAMPS.find((c) => c.id === "blue-gromp")!.spot;
    replay.tracks[0].u.fill(gromp.u, 16);
    replay.tracks[0].v.fill(gromp.v, 16);
    // The first post-kill update includes 90 gold plus ten seconds of income.
    replay.purses = [{ t: [75, 85], earned: [520, 630], money: [] }];
    return replay;
  }

  test("delayed opening gold clears Blue only when reported, leaving Gromp up", () => {
    const replay = lateBuffReward();
    expect(at(84, "blue-blue", replay).down).toBe(false);
    expect(at(85, "blue-blue", replay)).toMatchObject({ down: true, left: 300 });
    expect(at(85, "blue-gromp", replay).down).toBe(false);
    expect(renderedCamp(replay, 85, "blue-blue", true).dots).toBe(0);
  });

  test("an opening Gromp reward cannot be inflated by a completed quest or sparse income", () => {
    const replay = lateBuffReward();
    replay.purses![0].earned[1] -= 10;
    expect(at(85, "blue-blue", replay).down).toBe(false);
    expect(at(85, "blue-gromp", replay).down).toBe(true);
  });

  test("a delayed reward needs both observations and uninterrupted life", () => {
    for (const missing of [15, 25, null]) {
      const replay = lateBuffReward();
      if (missing === null) replay.tracks[0].respawns = [20];
      else replay.tracks[0].source[missing] = 0;
      expect(at(85, "blue-blue", replay).down).toBe(false);
      expect(at(85, "blue-gromp", replay).down).toBe(false);
    }
  });

  test("an unavailable buff cannot take the next camp's overlapping reward", () => {
    const replay = clearGroup("blue-blue", [90, 90]);
    replay.players[0].role = "jungle";
    const track = replay.tracks[0];
    track.u.fill(track.u[0]! - 800 / 15350, 24);
    expect(at(184, "blue-blue", replay).left).toBe(298);
    expect(at(184, "blue-gromp", replay).left).toBe(135);
  });

  test("Gromp has a shorter pull range and one reward cannot clear the adjacent buff", () => {
    for (const offset of [1100, 1200]) {
      const replay = clearGroup("blue-gromp", [90]);
      replay.players[0].role = "jungle";
      const track = replay.tracks[0];
      track.u.fill(track.u[0]! + offset / 15350, 22);
      expect(at(182, "blue-gromp", replay).down).toBe(offset === 1100);
      expect(at(182, "blue-blue", replay).down).toBe(offset === 1200);
    }
  });

  test("mid lane gold inside the expanded Raptor circle cannot clear the camp", () => {
    const replay = clearGroup("blue-raptors", groups.raptors);
    const track = replay.tracks[0];
    const mid = (track.u[0]! + track.v[0]!) / 2;
    track.u.fill(mid);
    track.v.fill(mid);
    expect(at(200, "blue-raptors", replay).down).toBe(false);
  });

  test("remaining in the extended range prevents an early leftover despawn", () => {
    const replay = clearGroup("blue-wolves", [55]);
    const track = replay.tracks[0];
    track.u.fill(track.u[0]! - 1250 / 15350, 26);
    expect(at(220, "blue-wolves", replay).down).toBe(false);
  });

  test("does not time an incomplete group or backfill a missing clear", () => {
    const partial = clearGroup("blue-wolves", [55]);
    expect(at(200, "blue-wolves", partial).left).toBeNull();
    const gap = clearGroup("blue-krugs", groups.krugs);
    gap.tracks[0].source[26] = 0;
    expect(at(210, "blue-krugs", gap).left).toBeNull();
  });

  for (const view of [0, 1] as const) {
    test(`delayed large wolf gold completes the earlier pair in view ${view}`, () => {
      const id = view ? "red-wolves" : "blue-wolves";
      const replay = clearGroup(id, [], view);
      replay.players[0].role = "jungle";
      replay.players[0].team = "us";
      // Both small wolves, then a large wolf with a treat. The gold
      // snapshots fall on opposite sides of a passive income tick.
      replay.purses = [{ t: [180, 186, 194], earned: [500, 540, 634], money: [] }];
      replay.tracks[0].u.fill(0.5, 27);
      replay.events = [{ kind: "plate", t: 190, team: "them", actor: null, target: null,
        assists: [], detail: null, u: null, v: null }];
      expect(at(193, id, replay).down).toBe(false);
      expect(at(194, id, replay)).toMatchObject({ left: 135, down: true });
      expect(renderedCamp(replay, 194, id, true).dots).toBe(0);
      expect(at(314, id, replay).left).toBe(15);
      expect(at(329, id, replay).down).toBe(false);
    });
  }

  test("one small wolf plus delayed large wolf gold leaves a wolf unaccounted for", () => {
    const replay = clearGroup("blue-wolves", [15, 55]);
    replay.players[0].role = "jungle";
    replay.tracks[0].u.fill(0.5, 23);
    expect(at(184, "blue-wolves", replay).down).toBe(false);
  });

  test("a delayed ambiguous wolf reward alone cannot prove a clear", () => {
    const replay = clearGroup("blue-wolves", [85]);
    replay.players[0].role = "jungle";
    replay.tracks[0].u.fill(0.5, 21);
    expect(at(182, "blue-wolves", replay).down).toBe(false);
  });

  test("a large wolf with pet gold cannot be mistaken for the entire camp", () => {
    const replay = clearGroup("blue-wolves", [85]); // 55 + 30 bonus can also equal a whole camp's base gold
    replay.players[0].role = "jungle";
    expect(at(200, "blue-wolves", replay).left).toBeNull();
  });

  test("handles a pet reward on the large monster during a multi-monster clear", () => {
    const replay = clearGroup("blue-wolves", [15, 75, 15]); // 55 + 20 pet gold
    replay.players[0].role = "jungle";
    expect(at(186, "blue-wolves", replay)).toMatchObject({ left: 135, estimated: true });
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

  test("rejects a reward with no fresh position, then accepts a later covered reward", () => {
    const replay = recordedCamp();
    replay.tracks[0].source[100 - replay.start] = 0;
    expect(at(100, "blue-blue", replay).left).toBeNull();
    expect(at(160, "blue-blue", replay)).toMatchObject({ left: 300, estimated: true });
    expect(at(382, "blue-blue", replay)).toMatchObject({ left: 78, estimated: true });
  });

  test("uses a short bridged position gap only after the confirming sighting arrives", () => {
    const replay = clearGroup("blue-blue", [90]);
    replay.walk = { gap_s: 10, speed: .05, slack: .05 };
    replay.tracks[0].joins = Array(441).fill(false);
    replay.tracks[0].respawns = [];
    replay.tracks[0].source.fill(0, 21, 24);
    expect(at(182, "blue-blue", replay).down).toBe(false);
    expect(at(183, "blue-blue", replay).down).toBe(false);
    expect(at(184, "blue-blue", replay)).toMatchObject({ down: true, estimated: true, left: 300 });
  });

  test("a long position cut cannot be used to invent a clear", () => {
    const replay = clearGroup("blue-blue", [90]);
    replay.walk = { gap_s: 10, speed: .05, slack: .05 };
    replay.tracks[0].joins = Array(441).fill(false);
    replay.tracks[0].respawns = [];
    replay.tracks[0].source.fill(0, 21, 42);
    expect(at(220, "blue-blue", replay).down).toBe(false);
  });

  test("a confirmed large-monster kill can clear leftovers after an observed departure", () => {
    const replay = clearGroup("blue-wolves", [55]);
    const centre = CAMPS.find((c) => c.id === "blue-wolves")!.spot;
    replay.tracks[0].u.fill(centre.u + 1400 / 15350, 26);
    expect(at(195, "blue-wolves", replay).down).toBe(false);
    expect(at(196, "blue-wolves", replay)).toMatchObject({ down: true, estimated: true, left: 135 });
    expect(renderedCamp(replay, 196, "blue-wolves", true)).toEqual({ dots: 0, text: [] });
  });

  test("losing sight of the player is not proof that leftover monsters despawned", () => {
    const replay = clearGroup("blue-wolves", [55]);
    replay.tracks[0].source.fill(0, 26);
    expect(at(220, "blue-wolves", replay).down).toBe(false);
  });

  test("another player still fighting the camp prevents a departure-based clear", () => {
    const replay = clearGroup("blue-wolves", [55]);
    const centre = CAMPS.find((c) => c.id === "blue-wolves")!.spot;
    replay.tracks.push({ ...replay.tracks[0], u: [...replay.tracks[0].u] });
    replay.tracks[0].u.fill(centre.u + 1400 / 15350, 26);
    expect(at(220, "blue-wolves", replay).down).toBe(false);
  });

  test("does not rely on the corrected leftover despawn behavior before patch 25.19", () => {
    const replay = clearGroup("blue-wolves", [55]);
    replay.game.patch = "25.18";
    const centre = CAMPS.find((c) => c.id === "blue-wolves")!.spot;
    replay.tracks[0].u.fill(centre.u + 1400 / 15350, 26);
    expect(at(220, "blue-wolves", replay).down).toBe(false);
  });

  test("detects a kited Wolves clear from sparse rewards without losing progress on passive gold", () => {
    const replay = clearGroup("blue-wolves", []);
    const centre = CAMPS.find((c) => c.id === "blue-wolves")!.spot;
    replay.tracks[0].u.fill(centre.u + 800 / 15350);
    replay.tracks[0].source.fill(0);
    for (const t of [186, 192, 198]) replay.tracks[0].source[t - replay.start] = 1;
    replay.purses = [{ t: [180, 186, 187, 192, 193, 198], earned: [500, 527, 529, 594, 597, 622], money: [] }];
    expect(at(197, "blue-wolves", replay).down).toBe(false);
    expect(at(198, "blue-wolves", replay)).toMatchObject({ left: 135, down: true, estimated: true });
    expect(renderedCamp(replay, 198, "blue-wolves", true)).toEqual({ dots: 0, text: [] });
    expect(renderedCamp(replay, 318, "blue-wolves", true)).toEqual({ dots: 0, text: ["~0:15"] });
    expect(renderedCamp(replay, 333, "blue-wolves", true).dots).toBe(1);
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
