import { describe, expect, test } from "vitest";
import { sees, sight, SIGHT } from "./vision";

const me = { spot: { u: 0.5, v: 0.5 }, radius: SIGHT.champion };
const open = () => false;
const wall = ({ u }: { u: number }) => u > 0.53 && u < 0.54;

describe("vision", () => {
  test("reaches as far as its radius", () => {
    expect(sees([me], { u: 0.56, v: 0.5 }, open)).toBe(true);
    expect(sees([me], { u: 0.6, v: 0.5 }, open)).toBe(false);
  });

  test("stops at a wall", () => {
    expect(sees([me], { u: 0.56, v: 0.5 }, wall)).toBe(false);
    expect(Math.max(...sight(me, wall).map((p) => p.u))).toBeLessThan(0.54);
  });
});
