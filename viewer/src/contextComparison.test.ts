import { expect, test } from "vitest";
import type { Clip, ClipEvent, Role, Team } from "./api";
import { comparisonWindow, outcome } from "./contextComparison";

function fixture(start = 100, end = 180): Clip {
  const roles: Role[] = ["top", "jungle", "mid", "bot", "support"];
  const players = (["us", "them"] as Team[]).flatMap((team) => roles.map((role) => ({ team, role, name: role, champion: role })));
  return {
    start, end, players,
    events: [100, 110, 120].map((t) => ({ t, kind: "plate", team: "us", actor: 3, target: null, assists: [], detail: null, u: .9, v: .3 } satisfies ClipEvent)),
    purses: players.map(() => ({ t: [100, 110, 120], earned: [500, 600, 750], money: [0, 100, 250] })),
    tracks: players.map(() => ({ u: Array(end - start + 1).fill(.5), v: Array(end - start + 1).fill(.5), source: Array(end - start + 1).fill(1),
      alive: Array(end - start + 1).fill(true), joins: Array(end - start + 1).fill(true), respawns: [] })),
  } as unknown as Clip;
}

test("zero aligns different decision clocks and stops both panes at the shared endpoint", () => {
  const source = fixture(90, 180), match = fixture(290, 335);
  const window = comparisonWindow(source, 100, match, 300, 60);
  expect(window).toEqual({ from: -10, to: 35 });
  expect([100 + 0, 300 + 0]).toEqual([100, 300]);
  expect(comparisonWindow(source, 95, match, 300, 60).from).toBe(-5);
});

test("recorded plates and team earned gold use the same interval and exclude events at zero", () => {
  const clip = fixture();
  expect(outcome(clip, 100, 0).gains[0]).toEqual({ team: "us", gold: 0, plates: 0 });
  expect(outcome(clip, 100, 20).gains[0]).toEqual({ team: "us", gold: 1250, plates: 2 });
  expect(outcome(clip, 100, 20).events.map((event) => event.t)).toEqual([110, 120]);
  expect(outcome(clip, 100, -5).events).toEqual([]);
});

test("missing gold stays unknown and rewinding a recording cut keeps elapsed clocks intact", () => {
  const clip = fixture();
  clip.purses = [];
  clip.tracks.forEach((track) => {
    for (let i = 1; i < 20; i++) { track.source[i] = 0; track.u[i] = track.v[i] = null; }
  });
  const after = outcome(clip, 100, 25), before = outcome(clip, 100, 0);
  expect(after.gaps.length).toBeGreaterThan(0);
  expect(before.gaps).toEqual([]);
  expect(after.gains[0].gold).toBeNull();
  expect(comparisonWindow(clip, 100, fixture(290, 335), 300, 60)).toEqual({ from: 0, to: 35 });
});
