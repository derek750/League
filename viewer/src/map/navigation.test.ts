import { expect, test } from "vitest";
import { findRoute, type Navigation } from "./navigation";
import { mirrorSpot } from "./terrain";

const sample = (): Navigation => ({ u: 0, v: 0, cell: 0.1, units: 1000, width: 10, height: 10, blocked: new Uint8Array(100) });

test("routes around a wall through the nearer opening and preserves the route when mirrored", () => {
  const grid = sample();
  for (let y = 2; y < 8; y++) grid.blocked[y * 10 + 4] = 3;
  const a = { u: 0.25, v: 0.29 }, b = { u: 0.64, v: 0.38 };
  const path = findRoute(grid, a, b, "blue", false)!;
  expect(path.distance).toBeGreaterThan(Math.hypot(b.u - a.u, b.v - a.v) * grid.units);
  expect(path.points.some((p) => p.v < 0.2)).toBe(true);
  expect(path.points.every((p) => p.v < 0.8)).toBe(true);
  for (let i = 1; i < path.points.length; i++) {
    const from = path.points[i - 1], to = path.points[i];
    for (let j = 0; j <= 100; j++) {
      const u = from.u + (to.u - from.u) * j / 100;
      const v = from.v + (to.v - from.v) * j / 100;
      expect(grid.blocked[Math.floor(v / grid.cell) * 10 + Math.floor(u / grid.cell)]).toBe(0);
    }
  }
  const reflected = findRoute(grid, mirrorSpot(a), mirrorSpot(b), "blue", true)!;
  expect(reflected.distance).toBeCloseTo(path.distance);
});

test("disallows diagonal corner cutting and respects team-only terrain", () => {
  const grid = sample();
  grid.blocked.fill(3);
  grid.blocked[11] = grid.blocked[22] = 0;
  expect(findRoute(grid, { u: 0.15, v: 0.15 }, { u: 0.25, v: 0.25 }, "blue", false)).toBeNull();
  grid.blocked[12] = grid.blocked[21] = 1;
  expect(findRoute(grid, { u: 0.15, v: 0.15 }, { u: 0.25, v: 0.25 }, "blue", false)).toBeNull();
  expect(findRoute(grid, { u: 0.15, v: 0.15 }, { u: 0.25, v: 0.25 }, "red", false)?.distance).toBeCloseTo(Math.SQRT2 * 100);
});

test("a turret marker partly in a wall still has an in-range approach", () => {
  const grid = { ...sample(), units: 500 };
  for (let y = 0; y < 10; y++) {
    for (let x = 5; x < 10; x++) grid.blocked[y * 10 + x] = 3;
  }
  const start = { u: 0.15, v: 0.45 }, turret = { u: 0.73, v: 0.45 };
  expect(findRoute(grid, start, turret, "red", false, 150)).toBeNull();
  const route = findRoute(grid, start, turret, "red", false, 150, true)!;
  const stop = route.points.at(-1)!;
  expect(route.distance).toBeGreaterThan(0);
  expect(route.points.every((point) => point.u < 0.5)).toBe(true);
  expect(Math.hypot(stop.u - turret.u, stop.v - turret.v) * grid.units).toBeLessThanOrEqual(150);
});
