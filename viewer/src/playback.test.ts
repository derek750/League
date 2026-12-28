import { describe, expect, test } from "vitest";
import type { Clip, HudState, Track } from "./api";
import { clock, hudAt, seenAt, timersAt, trailAt } from "./playback";

// Seen at 0 and 1, filled in at 2, unknown at 3 and 4, seen again far away at 5, dead at 6, then unknown.
const track: Track = {
  u: [0.1, 0.2, 0.3, null, null, 0.9, 0.9, null],
  v: [0.5, 0.5, 0.5, null, null, 0.5, 0.5, null],
  source: [1, 1, 2, 0, 0, 1, 1, 0],
  alive: [true, true, true, null, null, true, false, null],
  joins: [true, true, false, false, false, false, false, false],
  respawns: [],
};

describe("where a player is", () => {
  test("moves smoothly between seconds that may be joined", () => {
    expect(seenAt(track, 0.5)).toEqual({ kind: "here", observed: true, spot: { u: expect.closeTo(0.15), v: 0.5 } });
  });
  test("says when a position was filled in", () => {
    expect(seenAt(track, 2)).toMatchObject({ kind: "here", observed: false });
  });
  test("is not guessed across a gap, only last seen", () => {
    expect(seenAt(track, 4.5)).toEqual({ kind: "lost", lastSeen: { u: 0.3, v: 0.5, ago: 2 } });
  });
  test("stays put rather than gliding towards a gap", () => {
    expect(seenAt(track, 2.9)).toMatchObject({ spot: { u: 0.3 } });
  });
  test("is dead until they respawn, and then unknown until somebody sees them", () => {
    expect(seenAt(track, 6)).toEqual({ kind: "dead" });
    expect(seenAt(track, 7)).toEqual({ kind: "dead" });
    expect(seenAt({ ...track, respawns: [7] }, 7)).toEqual({ kind: "lost", lastSeen: null });
  });
});

test("a trail leaves gaps empty and marks filled-in parts", () => {
  expect(trailAt(track, 5).map((l) => [l.from.u, l.to.u, l.observed])).toEqual([[0.1, 0.2, true], [0.2, 0.3, false]]);
});

test("the score is the last one that has started", () => {
  const hud = [{ t: 10 }, { t: 20 }, { t: 35 }] as HudState[];
  expect([5, 10, 19.9, 20, 99].map((t) => hudAt(hud, t).t)).toEqual([10, 10, 10, 20, 35]);
});

test("timers count down to the next spawn and vanish once it is up", () => {
  const clip = { countdowns: [{ kind: "baron", start: 0, spawns: 1200 }, { kind: "dragon", start: 0, spawns: 300 }, { kind: "dragon", start: 340, spawns: 640 }] } as Clip;
  expect(timersAt(clip, 290)).toEqual([{ kind: "dragon", left: 10 }, { kind: "baron", left: 910 }]);
  expect(timersAt(clip, 320)).toEqual([{ kind: "baron", left: 880 }]);
});

test("clock reads like the game's", () => expect([0, 65.9, 1500].map(clock)).toEqual(["0:00", "1:05", "25:00"]));
