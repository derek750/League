import { describe, expect, test } from "vitest";
import type { Clip } from "./api";
import { dispatch } from "./replayPlanner";
import { freeze, newPlan, project, revise, type Instruction } from "./hypothetical";
import { attacks, autoDamage, fighterAt, monsterAt, outerAt, rulesFor } from "./objectiveStats";

const walkable = { u: 0, v: 0, cell: 0.01, units: 15350, width: 100, height: 100, blocked: new Uint8Array(10_000) };

const fighter = { ad: 100, ap: 0, melee: false, attackSpeed: 1, moveSpeed: 350 };

describe("objective estimates", () => {
  test("version aliases match and rules never silently spill into other patches", () => {
    expect(rulesFor("16.4.123")).toEqual(rulesFor("26.4"));
    expect(rulesFor("16.10")).toBeNull();
    expect(rulesFor("15.9")).toEqual({ minor: 0 });
    expect(outerAt(839, true).thresholds).toHaveLength(5);
    expect(outerAt(840, true).thresholds).toHaveLength(0);
    expect(outerAt(840, true).gold).toBe(0);
    expect(rulesFor(null)).toBeNull();
  });

  test("26.1 uses variable plate HP and minute decay", () => {
    expect(outerAt(659).thresholds).toEqual([8100, 6750, 4950, 2700, 0]);
    expect(outerAt(659)).toMatchObject({ gold: 120, armor: 60 });
    expect(outerAt(660)).toMatchObject({ gold: 110, armor: 45 });
    expect(outerAt(900)).toMatchObject({ gold: 80, armor: 0 });
    expect(autoDamage(fighter, outerAt(600))).toBeCloseTo(62.5);
    expect(autoDamage({ ...fighter, ap: 100, melee: true }, outerAt(600))).toBeCloseTo(120);
  });

  test("hit timing, post-plate armor and starting HP determine which plates pay", () => {
    const attackers = [{ name: "A", arrive: 2, stats: fighter }];
    const one = attacks(outerAt(900), attackers, 900, 3, 8200, 1);
    expect(one.events.map((e) => e.t)).toEqual([2, 3]);
    expect(one.events[1].damage).toBeCloseTo(100 / 1.2);
    expect(one.gold).toBe(80);
    expect(attacks(outerAt(900), attackers, 900, 3, 8200, 4).events[1].damage).toBeCloseTo(100 / 1.3);
    expect(attacks(outerAt(900), attackers, 900, 4, 8100, 4).gold).toBe(0);
  });

  test("monster growth floors and a shared last hit", () => {
    const herald = monsterAt("herald", 6);
    expect(herald.max).toBe(11718);
    expect(herald.armor).toBeCloseTo(87.92);
    expect(monsterAt("herald", 18).max).toBe(18900);
    expect(autoDamage(fighter, herald)).toBeCloseTo(10000 / 187.92);
    const result = attacks(herald, ["A", "B"].map((name) => ({ name, stats: fighter, arrive: 0 })), 900, 5, 100, 4);
    expect(result.events).toHaveLength(2);
    expect(result.hp).toBe(0);
    expect(result.gold).toBe(100);
  });
});

function fixture() {
  const base = {
    attackdamage: 100, attackdamageperlevel: 2, attackspeed: 1, attackspeedperlevel: 1,
    hp: 500, hpperlevel: 80, movespeed: 350, attackrange: 500,
  };
  return {
    game: { id: "made-up", patch: "16.4" }, stats_patch: "16.4", view: 0, start: 900, end: 902,
    players: [{ team: "us", role: "bot", champion: "Ashe", base }, { team: "them", role: "bot", champion: "Jinx", base }],
    tracks: [0.8, 0.2].map((u) => ({ u: [u, 0.99], v: [0.3, 0.99], source: [1, 1], alive: [true, true], respawns: [] })),
    us: { side: "blue" }, them: { side: "red" }, buildings: [{ id: "red-tower-bot-outer", u: 0.81, v: 0.3, down: [] }],
    hud: [{ t: 900, players: [{ level: 1 }, { level: 1 }] }, { t: 901, players: [{ level: 18 }, { level: 18 }] }],
    events: [{ t: 901, kind: "herald" }, { t: 901, kind: "plate", u: 0.81, v: 0.3 }],
    countdowns: [{ kind: "herald", start: 0, spawns: 900 }],
    items: { Sword: { stats: { ad: 10 } } }, bags: [[{ t: 901, items: ["Sword"] }]],
  } as unknown as Clip;
}

const order: Instruction = {
  side: "blue", actors: ["bot"], target: "outer", lane: "bot", hp: null, delay: 2, shift: null,
};

test("the fork excludes future positions, items, plates and levels", () => {
  const clip = fixture();
  expect(freeze(clip, 900).players[0].path).toEqual([{ t: 0, u: 0.8, v: 0.3, gap: false }]);
  expect(fighterAt(clip, 0, 900)?.ad).toBe(100);
  const plan = revise(clip, newPlan(), { orders: [order], seconds: 12, question: null, lookup: null }, null);
  const forecast = project(clip, 900, plan, walkable);
  expect(forecast.reports[0].opening).toBe(9000);
  expect(forecast.reports[0].events[0].t).toBe(2);
  expect(forecast.reports[0].gold).toBe(80);
  expect(forecast.scene.players[1].path).toHaveLength(1);
  expect(forecast.reports[0].events[0].damage).toBe(100);
});

test("a follow-up changes timing on the same actor without re-reading future sightings", () => {
  const clip = fixture();
  const original = revise(clip, newPlan(), { orders: [order], seconds: 40, question: null, lookup: null }, null);
  const edit: Instruction = { ...order, actors: [], target: "previous", lane: null, delay: null, shift: 3 };
  const revised = revise(clip, original, { orders: [edit], seconds: null, question: null, lookup: null }, null);
  expect(revised.orders.get(0)?.delay).toBe(5);
  expect(original.orders.get(0)?.delay).toBe(2);
  expect(revised.orders.get(0)?.lane).toBe("bot");
  clip.tracks[0].source[0] = 2;
  const pending = project(clip, 900, revised, walkable);
  expect(pending.unplaced).toEqual([0]);
  expect(pending.reports).toEqual([]);
  const manual = project(clip, 900, revised, walkable, new Map([[0, { u: 0.4, v: 0.2 }]]));
  expect(manual.unplaced).toEqual([]);
  expect(manual.scene.players[0].path[0]).toMatchObject({ u: 0.4, v: 0.2 });
  expect(manual.warnings.join(" ")).toMatch(/manual start/);
});

test("reject ambiguous actors, maintain a local pin and check Herald availability at the fork", () => {
  const clip = fixture();
  const intent = (step: Instruction) => ({ orders: [step], seconds: null, question: null, lookup: null });
  expect(() => revise(clip, newPlan(), intent({ ...order, side: "unspecified" }), null)).toThrow();
  const plan = revise(clip, newPlan(), intent({ ...order, target: "herald", lane: null }), null);
  expect(project(clip, 900, plan, walkable).reports[0].health.max).toBe(11718);
  expect(() => project(clip, 901, plan, walkable)).toThrow(/already/);
  const pin = { u: 0.7, v: 0.2 };
  const move = revise(clip, newPlan(), intent({ ...order, target: "pin", lane: null }), pin);
  expect(project(clip, 900, move, walkable).scene.players[0].path.at(-1)?.u).toBeCloseTo(0.7);
});

test("a contest keeps both routes but makes no kill or payout prediction", () => {
  const clip = fixture();
  const take = { ...order, target: "herald" as const, lane: null };
  const intent = { orders: [take, { ...take, side: "red" as const }], seconds: 45, question: null, lookup: null };
  const result = project(clip, 900, revise(clip, newPlan(), intent, null), walkable);
  expect(result.reports).toHaveLength(0);
  expect(result.lines).toHaveLength(2);
  expect(result.warnings.join(" ")).toMatch(/contested/);
});

test("an order crossing 14:00 cannot pay a 2025 plate after expiration", () => {
  const attackers = [{ name: "A", arrive: 1, stats: fighter }];
  const hits = attacks(outerAt(839, true), attackers, 839, 3, 4020, 0);
  expect(hits.gold).toBe(0);
  expect(hits.hp).toBeLessThan(4000);
});

test("branches reuse recent sightings without reading future positions or crossing deaths", () => {
  const clip = fixture();
  const plan = revise(clip, newPlan(), { orders: [{ ...order, target: "lane", lane: "mid" }], seconds: null, question: null, lookup: null }, null);
  const track = clip.tracks[0];
  for (const source of [0, 2]) {
    track.source[1] = source;
    const result = project(clip, 901, plan, walkable);
    expect(result.scene.players[0].path[0]).toMatchObject({ u: 0.8, v: 0.3 });
    expect(result.warnings.join(" ")).toMatch(/last seen 1s/);
  }
  track.alive[1] = false;
  expect(project(clip, 901, plan, walkable).unplaced).toEqual([0]);
  track.alive[1] = true;
  track.respawns.push(1);
  expect(project(clip, 901, plan, walkable).unplaced).toEqual([0]);
  track.respawns = [];
  clip.end = 906;
  expect(project(clip, 906, plan, walkable).unplaced).toEqual([0]);
});

test("a mid inner order targets the surviving turret with its own defenses and plate rewards", async () => {
  const clip = fixture();
  clip.game.patch = "16.9";
  clip.stats_patch = "16.9";
  clip.players[0].champion = "Yunara";
  clip.buildings = [
    { ...clip.buildings[0], id: "red-tower-mid-outer", down: [{ start: 900, end: null }], u: 0.81 },
    { ...clip.buildings[0], id: "red-tower-mid-inner", u: 0.85 },
  ];
  // The earlier plate was on the nearby outer and must not reduce inner HP.
  clip.events = [{ ...clip.events[1], t: 899, u: 0.81 }];
  const m = { clip, now: 901, scene: { from: 901, to: 902 } };
  const response = await dispatch("yunara hitting inner mid turret", m);
  if (response.type !== "plan") throw new Error("Expected a turret order");
  expect(response.intent.orders[0]).toMatchObject({ actors: ["Yunara"], target: "inner", lane: "mid" });
  const plan = revise(clip, newPlan(), response.intent, null);
  const report = project(clip, 900, plan, walkable).reports[0];
  expect(report).toMatchObject({ id: "red-tower-mid-inner", opening: 5000 });
  expect(report.events[0].damage).toBeCloseTo(62.5);
  expect(report.events.find((h) => h.plate)?.gold).toBe(120);
  clip.buildings[1].down.push({ start: 900, end: null });
  expect(() => project(clip, 900, plan, walkable)).toThrow("red mid inner turret is unavailable");
});

test("turret attacks wait for the routed arrival and disappear when the wall has no crossing", () => {
  const clip = fixture();
  const wall = new Uint8Array(walkable.blocked.length);
  clip.tracks[0].u[0] = 0.70;
  // A wall between the attacker and tower, with a gap farther up the lane.
  for (let y = 0; y < 38; y++) wall[y * 100 + 75] = 3;
  const grid = { ...walkable, blocked: wall };
  const plan = revise(clip, newPlan(), { orders: [order], seconds: 20, question: null, lookup: null }, null);
  const { scene, reports } = project(clip, 900, plan, grid);
  const path = scene.players[0].path;
  expect(path.some((point) => point.v > 0.38)).toBe(true);
  expect(reports[0].events[0].t).toBeCloseTo(path.at(-1)!.t);
  expect(reports[0].events[0].t).toBeGreaterThan(project(clip, 900, plan, walkable).reports[0].events[0].t);
  for (let y = 38; y < 100; y++) wall[y * 100 + 75] = 3;
  expect(project(clip, 900, plan, grid)).toMatchObject({ unrouted: [0], reports: [] });
  expect(project(clip, 900, plan, null)).toMatchObject({ unrouted: [0], reports: [] });
});

test("Herald and Baron use the pit approach and wait for the recorded spawn timer", async () => {
  for (const [target, wording] of [["herald", "Rift Herald"], ["baron", "Baron Nashor"]] as const) {
    const clip = fixture();
    clip.game.patch = "16.9";
    clip.tracks[0].u[0] = 0.35;
    clip.tracks[0].v[0] = 0.70;
    clip.events = [];
    clip.countdowns = [{ kind: target, start: 0, spawns: 910 }];
    const context = { clip, now: 900, scene: { from: 900, to: 902 } };
    const response = await dispatch("Blue bot takes " + wording, context);
    if (response.type !== "plan") throw new Error("Expected an objective order");
    const plan = revise(clip, newPlan(), response.intent, null);
    const forecast = project(clip, 900, plan, walkable);
    expect(forecast.lines.join(" ")).toContain("waits for 15:10");
    expect(forecast.reports[0].events[0].t).toBe(10);
  }
});

test("walk timing uses the champion's boots at the fork even without combat stats", () => {
  const clip = fixture();
  clip.players[0].base = { movespeed: 330 };
  clip.items = { Boots: { gold: 300, stats: { move_speed: 45 } }, Later: { gold: 400, stats: { move_speed: 80 } } };
  clip.bags = [[{ t: 900, items: ["Boots"] }, { t: 901, items: ["Later"] }]];
  const step: Instruction = { ...order, target: "pin", lane: null };
  const makePlan = (seconds: number) => revise(clip, newPlan(), { orders: [step], seconds, question: null, lookup: null },
    { u: 0.8, v: 0.5 });
  const forecast = project(clip, 900, makePlan(20), walkable);
  expect(forecast.lines[0]).toContain("375 MS");
  expect(forecast.scene.players[0].path.at(-1)?.t).toBeCloseTo(2 + 0.2 * 15350 / 375);
  const truncated = project(clip, 900, makePlan(4), walkable);
  expect(truncated.scene.players[0].path.at(-1)?.v).toBeCloseTo(0.3 + 2 * 375 / 15350);
});
