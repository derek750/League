import { expect, test } from "vitest";
import { wavesAt } from "./minions";

const rules = { first_wave: 30, every: [[0, 30], [840, 25]] as [number, number][], speed: 0.02 };

test("no minions before the first wave, then one a lane for each team", () => {
  expect(wavesAt(rules, 29)).toHaveLength(0);
  expect(wavesAt(rules, 31)).toHaveLength(6);
  expect(wavesAt(rules, 61)).toHaveLength(12);
});

test("mid waves meet in the middle and then disappear", () => {
  const mid = (t: number) => wavesAt({ ...rules, every: [[0, 9999]] }, t).filter((w) => Math.abs(w.u - w.v) < 1e-9);
  expect(mid(30 + 30)).toEqual([{ team: "us", u: expect.closeTo(0.5), v: expect.closeTo(0.5) }, { team: "them", u: expect.closeTo(0.5), v: expect.closeTo(0.5) }]);
  expect(mid(30 + 60)).toEqual([]);
});
