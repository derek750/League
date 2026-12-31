import { describe, expect, test } from "vitest";
import type { Clip } from "./api";
import { assumptions, forkAt, siege, simulate } from "./trade";

const testFork = () => ({
  players: (["bot", "support", "top", "jungle"] as const).map((role) => ({
    role, champion: role, u: role === "bot" || role === "support" ? 0.8 : 0.3, v: 0.4,
  })),
  tower: { u: 0.8, v: 0.4 }, pit: { u: 0.3, v: 0.4 }, down: [],
});

describe("Herald trade", () => {
  test("observed starts use only the current frame, including on a reflected replay", () => {
    const clip = {
      start: 900, end: 960, game: { patch: "16.1.1" }, view: 1, us: { side: "red" },
      events: [], buildings: [{ id: "red-tower-bot-outer", u: 0.7, v: 0.1, down: [] }],
      players: testFork().players.map((p) => ({ ...p, team: ["bot", "support"].includes(p.role) ? "them" : "us" })),
      tracks: testFork().players.map((p) => ({ u: [p.u], v: [p.v], source: [1], alive: [true] })),
    } as unknown as Clip;
    const fork = forkAt(clip, 900, false);
    if (typeof fork === "string") throw new Error(fork);
    expect(fork.players[0].u).toBe(0.8);
    expect(fork.pit.u).toBeCloseTo(1 - 0.703);
    clip.tracks[0].source[0] = 2;
    expect(typeof forkAt(clip, 900, false)).toBe("string");
  });

  test("wave ends exactly on a plate break and partial damage earns nothing", () => {
    expect(siege(-5, assumptions)).toEqual({ damage: 0, breaks: [] });
    expect(siege(5, assumptions)).toEqual({ damage: 500, breaks: [] });
    expect(siege(60, { ...assumptions, wave: 33 })).toEqual({ damage: 1950, breaks: [6, 33] });
  });

  test("same opening, different orders and no payouts after first contact", () => {
    const fork = testFork();
    const stay = simulate(fork, "stay", assumptions);
    expect(stay.plates).toEqual([6, 33]);
    expect([stay.blueGold, stay.redGold]).toEqual([160, 100]);
    const rotate = simulate(fork, "rotate", assumptions);
    expect(rotate.contested).toBe(true);
    expect(rotate.end).toBeCloseTo((0.5 * 15350 - 350) / assumptions.speed);
    expect([rotate.blueGold, rotate.redGold]).toEqual([0, 0]);
    expect(simulate(fork, "rotate", { ...assumptions, herald: 10 }).objective).toBe(true);
  });

  test("horizon truncates movement and income", () => {
    const short = simulate(testFork(), "rotate", { ...assumptions, seconds: 5 });
    expect(short.scene.players[0].path.at(-1)?.t).toBe(5);
    expect(short.objective).toBe(false);
    expect(short.contested).toBe(false);
    expect(simulate(testFork(), "stay", { ...assumptions, seconds: 5 }).blueGold).toBe(0);
  });

  test("earlier patch requires explicit assumptions and future events stay out of the fork", () => {
    const clip = {
      start: 900, end: 960, game: { patch: "15.9" }, view: 0, us: { side: "blue" },
      events: [{ kind: "herald", t: 901 }],
      buildings: [{ id: "red-tower-bot-outer", u: 0.9, v: 0.3, down: [] }],
      players: [], tracks: [],
    } as unknown as Clip;
    expect(typeof forkAt(clip, 900, false, true)).toBe("string");
    expect(typeof forkAt(clip, 900, true)).toBe("string");
    expect(typeof forkAt(clip, 900, true, true)).toBe("object");
    expect(typeof forkAt(clip, 901, true, false)).toBe("string");
  });
});
