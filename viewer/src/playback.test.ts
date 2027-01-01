import { describe, expect, test } from "vitest";
import type { Clip, HudState, Track } from "./api";
import { clock, hudAt, jumpTo, noData, pitsAt, recordingGaps, timelineGaps, seenAt, timersAt, trailAt, ultLeft } from "./playback";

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

describe("a short gap", () => {
  const walk = { speed: 0.05, slack: 0, gap_s: 10 };
  // Seen at 0 and 4, four seconds' walk apart.
  const gap: Track = {
    u: [0.1, null, null, null, 0.3], v: [0.5, null, null, null, 0.5], source: [1, 0, 0, 0, 1],
    alive: [true, null, null, null, true], joins: [false, false, false, false, false], respawns: [],
  };
  test("is walked across, and marked as an estimate", () => {
    expect(seenAt(gap, 1, walk)).toEqual({ kind: "here", observed: false, spot: { u: expect.closeTo(0.15), v: 0.5 } });
    expect(seenAt(gap, 0.5, walk)).toMatchObject({ spot: { u: expect.closeTo(0.125) } });
  });
  test("shows in the trail as an estimate", () => {
    expect(trailAt(gap, 4, 10, walk).map((l) => [l.from.u, l.to.u, l.observed])).toEqual(
      [[0.1, 0.15], [0.15, 0.2], [0.2, 0.25], [0.25, 0.3]].map(([a, b]) => [expect.closeTo(a), expect.closeTo(b), false]),
    );
  });
  test.each([
    ["is too long", gap, { ...walk, gap_s: 3 }],
    ["is too far to have walked", gap, { ...walk, speed: 0.01 }],
    ["ends in a death", { ...gap, alive: [true, null, null, null, false] }, walk],
    ["has a respawn in it", { ...gap, respawns: [2] }, walk],
  ])("is left alone if it %s", (_, track, limits) => {
    expect(seenAt(track as Track, 2, limits)).not.toMatchObject({ kind: "here" });
    expect(trailAt(track as Track, 4, 10, limits)).toEqual([]);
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

test("the pit marker swaps between live objectives and countdowns on the event second", () => {
  const clip = { countdowns: [
    { kind: "dragon", start: 0, spawns: 300 },
    { kind: "grub", start: 0, spawns: 480 },
    { kind: "herald", start: 0, spawns: 900, ends: 1024 },
    { kind: "baron", start: 0, spawns: 1200 },
    { kind: "elder", start: 925, spawns: 1285 },
    { kind: "baron", start: 1240, spawns: 1600 },
  ] } as Clip;
  const marker = (pit: string, at: number) => pitsAt(clip, at).find((m) => m.pit === pit);
  expect(marker("dragon", 299)).toMatchObject({ kind: "dragon", left: 1 });
  expect(marker("dragon", 300)).toMatchObject({ kind: "dragon", left: null });
  expect(marker("dragon", 925)).toMatchObject({ kind: "elder", left: 360 });
  expect(marker("baron", 899)).toMatchObject({ kind: "herald", left: 1 });
  expect(marker("baron", 900)).toMatchObject({ kind: "herald", left: null });
  expect(marker("baron", 1024)).toMatchObject({ kind: "baron", left: 176 });
  expect(marker("baron", 1200)).toMatchObject({ kind: "baron", left: null });
  expect(marker("baron", 1240)).toMatchObject({ kind: "baron", left: 360 });
  expect(marker("baron", 1600)).toMatchObject({ kind: "baron", left: null });
});

describe("recording gaps on the timeline", () => {
  const sample = { start: 100, end: 107, tracks: [track], walk: { speed: 0.05, slack: 0, gap_s: 10 } };

  test("measures missing seconds on the game clock and closes a cut at the clip boundary", () => {
    expect(recordingGaps(sample)).toEqual([{ start: 103, end: 105 }]);
    expect(recordingGaps({ ...sample, end: 104 })).toEqual([{ start: 103, end: 104 }]);
  });

  test("a scene clips the stripe but reports the entire recording gap", () => {
    expect(timelineGaps(sample, 104, 106)).toEqual([{ left: 104, right: 105, duration: 2 }]);
    expect(timelineGaps(sample, 101, 104)).toEqual([{ left: 103, right: 104, duration: 2 }]);
    expect(timelineGaps(sample, 105, 107)).toEqual([]);
  });

  test("a longer comparison marks the time beyond the shorter game", () => {
    expect(timelineGaps(sample, 105, 110)).toEqual([{ left: 107, right: 110, duration: 3 }]);
  });

  test("one visible champion or a walkable gap keeps playback covered", () => {
    const visible = { ...track, source: track.source.map(() => 1), alive: track.alive.map(() => true) };
    expect(recordingGaps({ ...sample, tracks: [track, visible] })).toEqual([]);
    expect(recordingGaps({ ...sample, walk: { ...sample.walk, speed: 1 } })).toEqual([]);
  });
});

test("clock reads like the game's", () => expect([0, 65.9, 1500].map(clock)).toEqual(["0:00", "1:05", "25:00"]));

test("jumping lands a few seconds before the next or previous event", () => {
  const events = [20, 21, 60];
  expect([0, 15, 16, 55].map((t) => jumpTo(events, t, 1))).toEqual([15, 16, 55, null]);
  expect([100, 55, 16, 15].map((t) => jumpTo(events, t, -1))).toEqual([55, 16, 15, null]);
});

test("an ultimate counts down from the cooldown for its rank", () => {
  const cooldowns = [120, 100, 80];
  expect([6, 11, 16].map((level) => ultLeft(cooldowns, level, 500, 530))).toEqual([90, 70, 50]);
  expect(ultLeft(cooldowns, 6, 500, 700)).toBe(0);
  expect(ultLeft(cooldowns, 6, null, 700)).toBe(0);
  expect(ultLeft([], 6, 500, 501)).toBe(0);
});

test("there is no data when nobody alive can be placed", () => {
  const here = { kind: "here", observed: true, spot: { u: 0, v: 0 } } as const;
  const lost = { kind: "lost", lastSeen: null } as const;
  const dead = { kind: "dead" } as const;
  expect([[lost, lost], [lost, dead], [lost, here], [dead, dead]].map(noData)).toEqual([true, true, false, false]);
});
