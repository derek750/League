import { describe, expect, test } from "vitest";
import type { Clip } from "./api";
import { campsAt, toggleCamp, type Cleared } from "./camps";

const clip = {
  camps: { first: { blue: 90, red: 90, gromp: 102, wolves: 90, raptors: 90, krugs: 102, scuttle: 210 }, again: { blue: 300, red: 300, gromp: 135, wolves: 135, raptors: 135, krugs: 135, scuttle: 150 } },
  scuttles: [{ kind: "top", start: 220, spawns: 370 }],
} as unknown as Clip;

const at = (t: number, id: string, cleared: Cleared = {}) => campsAt(clip, t, cleared).find((c) => c.id === id)!;

describe("camp timers", () => {
  test("count down to the first spawn, then know nothing", () => {
    expect(at(30, "blue-blue").left).toBe(60);
    expect(at(120, "blue-blue").left).toBeNull();
  });

  test("follow a recorded scuttle kill, on its own side of the river only", () => {
    expect(at(230, "scuttle-top")).toMatchObject({ left: 140, yours: false });
    expect(at(230, "scuttle-bot").left).toBeNull();
    expect(at(370, "scuttle-top").left).toBeNull();
  });

  test("start on a click, and a second click takes it back", () => {
    const camp = at(100, "blue-red");
    const cleared = toggleCamp(clip, 100, {}, camp);
    expect(at(160, "blue-red", cleared)).toMatchObject({ left: 240, yours: true });
    expect(at(99, "blue-red", cleared).left).toBeNull();
    expect(at(160, "blue-red", toggleCamp(clip, 160, cleared, camp)).left).toBeNull();
  });

  test("can't be cleared before it has spawned", () => {
    expect(toggleCamp(clip, 30, {}, at(30, "blue-red"))).toEqual({});
  });
});
