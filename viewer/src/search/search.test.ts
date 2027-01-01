import { describe, expect, test } from "vitest";
import type { Clip, ClipEvent, Moment, ReadStep, Track } from "../api";
import { emptyScene } from "../scene";
import { summary, timeline } from "./happened";
import { around, clubs, crop, forSearch, lay, likeMoment, nextSeat, partOf, sceneOf, SEATS, setRoute, slotsOf } from "./play";
import { PLAYS } from "./plays";
import { along, drawnRoad, Link, pen, roadsOf } from "./roads";
import { fateOf } from "./figures";
import { pitAt } from "./scenery";

/** One made-up player: a place for each second, where null is unseen and a string of digits gives the sources. */
const track = (spots: ([number, number] | null)[], source: string, more: Partial<Track> = {}): Track => ({
  u: spots.map((s) => s?.[0] ?? null), v: spots.map((s) => s?.[1] ?? null), source: [...source].map(Number), alive: spots.map((s) => (s ? true : null)),
  joins: spots.map((s, i) => !!s && !!spots[i + 1]), respawns: [], ...more,
});
const stand = (u: number, v: number, seconds = 11) => track(Array.from({ length: seconds }, () => [u, v]), "1".repeat(seconds));
const hud = (us = {}, them = {}) => ({ t: 0, us: { kills: 0, grubs: 0, heralds: 0, ...us }, them: { kills: 0, grubs: 0, heralds: 0, ...them }, players: [] });
const event = (e: Partial<ClipEvent> & Pick<ClipEvent, "t" | "kind">): ClipEvent => ({ team: "us", actor: null, target: null, assists: [], detail: null, u: null, v: null, ...e });
const clipOf = (tracks: Track[], more: Partial<Clip> = {}): Clip => ({
  view: 0, start: 100, end: 110, tracks, events: [], hud: [hud()], countdowns: [], buildings: [], walk: { speed: 0.05, slack: 0.05, gap_s: 10 },
  us: { name: "Blue team" }, them: { name: "Red team" }, game: { id: "made-up" },
  players: tracks.map((_, i) => ({ team: i < 5 ? "us" : "them", role: ["top", "jungle", "mid", "bot", "support"][i % 5], champion: "Nobody", name: `P${i}` })), ...more,
} as unknown as Clip);
const spot = (u: number, v: number) => ({ u, v });

describe("drawing", () => {
  test("keys 1 to 5 are ours and 6 to 0 are theirs", () => {
    expect(SEATS.map((s) => s.key).join("")).toBe("1234567890");
    expect(SEATS[4].id + SEATS[9].id).toBe("us-supportthem-support");
  });
  test("a click is a place to stand, a drag is a route over the whole play", () => {
    const here = setRoute(emptyScene(), "us-mid", [spot(0.5, 0.5)]);
    expect(here.players[0].path).toEqual([{ t: 0, u: 0.5, v: 0.5, gap: false }]);
    const there = setRoute(here, "us-mid", [spot(0.5, 0.5), spot(0.8, 0.5)]).players;
    expect(there).toHaveLength(1);
    expect(there[0].path[0]).toMatchObject({ t: 0, u: 0.5 });
    expect(there[0].path.at(-1)).toMatchObject({ t: 15, u: 0.8 });
  });
  test("changing a drawing taken from a game makes it the coach's own", () => {
    const copy = { ...emptyScene(), origin: { game_id: "made-up", start: 1, view: 0 as const } };
    expect(setRoute(copy, "us-top", [spot(0.1, 0.8)]).origin).toBeNull();
  });
  test("the next player is one of ours who isn't drawn yet", () => {
    const one = setRoute(emptyScene(), "us-jungle", [spot(0.5, 0.5)]);
    expect(nextSeat(one, "us-jungle")).toBe("us-mid");
    const all = ["top", "mid", "bot", "support"].reduce((s, r) => setRoute(s, `us-${r}`, [spot(0.1, 0.1)]), one);
    expect(nextSeat(all, "us-support")).toBeNull();
    expect(nextSeat(one, "us-any-0")).toBeNull();
  });
  test("a long route is thinned for the search, keeping its ends", () => {
    const line = Array.from({ length: 40 }, (_, i) => spot(0.1 + i * 0.02, 0.5));
    const drawn = setRoute(emptyScene(), "us-bot", line);
    const [sent] = forSearch(drawn).players;
    expect(drawn.players[0].path.length).toBeGreaterThan(20);
    expect(sent.path).toHaveLength(6);
    expect([sent.path[0].u, sent.path[5].u, sent.path[5].t]).toEqual([0.1, expect.closeTo(0.88), 15]);
  });
  test("starter plays can be searched as they are", () => {
    expect(PLAYS).toHaveLength(6);
    for (const play of PLAYS) {
      const spots = play.players.flatMap((p) => p.path);
      expect(spots.every((p) => p.u >= 0 && p.u <= 1 && p.v >= 0 && p.v <= 1 && p.t >= 0 && p.t <= play.seconds)).toBe(true);
      expect(new Set(play.players.map((p) => p.id)).size).toBe(play.players.length);
    }
  });
  test("the crop holds the whole drawing and stays on the map", () => {
    const [x, y, w] = crop(setRoute(emptyScene(), "us-top", [spot(0.02, 0.98), spot(0.2, 0.9)]));
    expect([x >= 0, y >= 0, x + w <= 1000, x <= 20, x + w >= 200]).toEqual([true, true, true, true, true]);
    expect(crop(emptyScene())).toEqual([0, 0, 1000]);
  });
});

describe("a sentence as it was read", () => {
  const path = [{ t: 0, u: 0.5, v: 0.5, gap: false }];
  const step = { says: "we group mid", must: [], better: [], seconds: 10, players: [{ id: "0", team: "us", role: "mid", path }, { id: "1", team: "us", role: null, path }, { id: "2", team: "us", role: null, path }] } as unknown as ReadStep;
  test("players without a role stay apart, and could be anyone on that team", () => {
    const scene = sceneOf(step);
    expect(new Set(scene.players.map((p) => p.id)).size).toBe(3);
    expect(scene.players[0].id).toBe("us-mid");
    expect([...slotsOf(scene)].sort()).toEqual([0, 1, 2, 3, 4]);
  });
  test("each step has its own part of a result", () => {
    const moment = { play_start: 100, play_end: 160, end: 170, step_starts: [100, 150] } as unknown as Moment;
    expect(partOf(moment, 1, 10)).toEqual({ from: 150, to: 160 });
    expect(partOf(moment, -1, 10)).toEqual({ from: 100, to: 160 });
  });
});

describe("paths", () => {
  test("recorded stretches are joined, filled-in ones are dashes, and unseen ones are left out", () => {
    const seen: [number, number][] = [[0.1, 0.5], [0.12, 0.5], [0.14, 0.5], [0.16, 0.5]];
    const [road] = roadsOf(clipOf([track([...seen, null, null], "112100", { joins: [true, true, true, false, false, false] })]));
    expect(road.links).toEqual([Link.Seen, Link.Guess, Link.Guess, Link.None, Link.None]);
    expect(pen(road, 0, 5)).toBe("M100.0 500.0L120.0 500.0M124.4 500.0L132.4 500.0M144.4 500.0L152.4 500.0");
    expect(along(road, 0.5)?.u).toBeCloseTo(0.11);
    expect(along(road, 4)).toBeNull();
  });
  test("a drawing copied from a game keeps its gaps", () => {
    const road = drawnRoad([{ t: 0, u: 0, v: 0, gap: false }, { t: 5, u: 1, v: 1, gap: true }]);
    expect(pen(road, 0, 1)).toBe("");
  });
});

describe("players in a result", () => {
  const gone = track([[0.5, 0.5], [0.5, 0.5], ...Array(9).fill(null)], "11000000000");
  test("somebody last seen before being killed is dead, until they respawn", () => {
    const kill = event({ t: 104, kind: "kill", team: "them", target: 0, u: 0.6, v: 0.6 });
    const clip = clipOf([gone], { events: [kill] });
    expect(fateOf(clip, 0, 103)?.kind).toBe("lost");
    expect(fateOf(clip, 0, 105)).toEqual({ kind: "dead", spot: spot(0.6, 0.6) });
    expect(fateOf(clipOf([{ ...gone, respawns: [6] }], { events: [kill] }), 0, 107)?.kind).not.toBe("dead");
  });
  test("only players seen lately are counted around the play", () => {
    const scene = setRoute(emptyScene(), "us-top", [spot(0.5, 0.5)]);
    const clip = clipOf([stand(0.5, 0.52), stand(0.9, 0.9), gone]);
    expect(around(clip, lay(scene, 0), 101)).toEqual([0, 2]);
    expect(around(clip, lay(scene, 0), 110)).toEqual([0]);
  });
  test("the drawing is turned when red made the play, and the map never is", () => {
    const dive = ["jungle", "bot"].reduce((s, r) => setRoute(s, `us-${r}`, [spot(0.9, 0.3)]), setRoute(emptyScene(), "them-bot", [spot(0.9, 0.35)]));
    expect(lay(dive, 0)).toEqual({ scene: dive, side: "us" });
    const { scene, side } = lay(dive, 1);
    expect(side).toBe("them");
    expect(scene.players.map((p) => p.team)).toEqual(["us", "them", "them"]);
    expect(scene.players[1].path[0]).toMatchObject({ u: expect.closeTo(0.7), v: expect.closeTo(0.1) });
    expect([...slotsOf(scene)].sort()).toEqual([3, 6, 8]);
    const red = [...Array.from({ length: 5 }, () => stand(0.2, 0.8)), stand(0.2, 0.8), stand(0.7, 0.12)];
    expect(around(clipOf(red), lay(dive, 1), 105)).toEqual([6]);
  });
  test("names go by the real sides, whoever the coach is", () => {
    const moment = { us: "A", them: "B" };
    expect(clubs({ ...moment, view: 0 } as Moment)).toEqual({ us: "A", them: "B" });
    expect(clubs({ ...moment, view: 1 } as Moment)).toEqual({ us: "B", them: "A" });
  });
  test("a moment becomes a drawing of the players asked for, and remembers its game", () => {
    const scene = likeMoment(clipOf([stand(0.5, 0.5), stand(0.6, 0.6)]), 100, 108, new Set([1]));
    expect(scene.players.map((p) => p.id)).toEqual(["us-jungle"]);
    expect([scene.seconds, scene.origin?.game_id]).toEqual([8, "made-up"]);
  });
});

describe("what happened", () => {
  const events = [event({ t: 101, kind: "kill" }), event({ t: 101, kind: "kill" }), event({ t: 102, kind: "kill", team: "them" }), event({ t: 109, kind: "tower" }), event({ t: 109, kind: "respawn" })];
  test("cards count kills and objectives for each side", () => {
    expect(summary(clipOf([], { events }), 100, 110)).toEqual([{ kind: "kill", team: "us", count: 2 }, { kind: "kill", team: "them", count: 1 }, { kind: "tower", team: "us", count: 1 }]);
  });
  test("timeline icons never sit on top of each other or leave the timeline", () => {
    const busy = Array.from({ length: 9 }, (_, i) => event({ t: 159 + (i % 2), kind: i % 3 ? "kill" : "tower", team: i % 2 ? "us" : "them" }));
    const at = timeline(clipOf([], { events: busy, start: 100, end: 160 }), 100, 160).map((m) => m.at);
    expect(at.every((x) => x >= 0 && x <= 1)).toBe(true);
    expect(at.slice(1).every((x, i) => x - at[i] >= 0.044)).toBe(true);
  });
});

describe("the pits", () => {
  const countdowns = [["dragon", 300], ["grub", 360], ["herald", 960], ["baron", 1500]].map(([kind, spawns]) => ({ kind, start: 0, spawns, ends: kind === "herald" ? 1000 : null })) as Clip["countdowns"];
  const at = (t: number, us = {}) => pitAt(clipOf([], { countdowns, hud: [hud(us)] as unknown as Clip["hud"] }), "baron", t);
  test("show what is there, or what comes next once it is taken", () => {
    expect(at(300)).toEqual({ kind: "grubs", left: 60 });
    expect(at(400)).toEqual({ kind: "herald", left: 560 });
    expect(at(700, { grubs: 3 })).toEqual({ kind: "herald", left: 260 });
    expect(at(1000, { heralds: 1 })).toEqual({ kind: "baron", left: 500 });
    expect(at(1600)).toEqual({ kind: "baron", left: 0 });
  });
  test("stay empty when this patch's timers aren't known", () => {
    expect(pitAt(clipOf([], { countdowns: [] }), "dragon", 400)).toBeNull();
  });
});
