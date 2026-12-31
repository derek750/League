import { describe, expect, test, vi } from "vitest";
import { api, type Clip } from "./api";
import { dispatch } from "./replayPlanner";
import { area, type Moment } from "./replayAnswers";

// Synthetic cash and total income diverge on a purchase. The replay starts
// after game zero, so position indexing must use the clip offset.
function replay(): Moment {
  const base = { ad: 55, hp: 500 };
  const state = { kills: 1, plates: 0, towers: 0, dragons: [], heralds: 0, barons: 0 };
  const player = { kills: 0, deaths: 0, assists: 1, level: 6 };
  const clip = {
    start: 400, end: 500, view: 0, game: { patch: "15.8" },
    us: { side: "blue", name: "Example Blue" }, them: { side: "red", name: "Example Red" },
    players: [
      { team: "us", role: "mid", champion: "Hwei", name: "Fox", base },
      { team: "them", role: "mid", champion: "Viktor", name: "Robin", base },
    ],
    tracks: [0,1].map(() => ({
      u: Array(101).fill(0.5), v: Array(101).fill(0.5), alive: Array(101).fill(true),
      source: Array(101).fill(1), joins: Array(101).fill(true), respawns: [],
    })),
    purses: [
      { t: [400, 410, 425, 436], earned: [1400, 1450, 1540, 2340], money: [240, 290, 380, 1180] },
      { t: [400, 410, 415, 420, 435, 436], earned: [1350, 1490, 1536, 1550, 1600, 2000], money: [100, 240, 286, 5, 55, 455] },
    ],
    events: [{ kind: "kill", t: 419, actor: 0, target: 1, assists: [], team: "us", u: 0.5, v: 0.5 }],
    bags: [[], [{ t: 415, items: ["Shoes"] }, { t: 440, items: ["Hat"] }]],
    items: {}, countdowns: [{ kind: "dragon", start: 395, spawns: 470 }],
    hud: [{ t: 400, us: state, them: state, players: [player, player] }],
  } as unknown as Clip;
  return { clip, now: 410, scene: { from: 410, to: 435 } };
}

async function read(text: string, moment: Moment) {
  const res = await dispatch(text, moment);
  if (res.type !== "reply") throw Error("Read-only question proposed a scene edit");
  return res.reply;
}

describe("the coach can inspect a play without changing the scene", () => {
  test("a lane question reads the current selection locally, with a strict right boundary", async () => {
    const m = replay();
    const before = structuredClone(m.clip);
    const model = vi.spyOn(api, "interpret").mockRejectedValue(new Error("offline"));
    try {
      const reply = await read("how much gold viktor gets mid here", m);
      expect(reply.answer).toMatch(/Viktor.*110g.*mid.*6:50.*7:15/);
      expect(reply.details.join(" ")).toMatch(/passive/);
      expect(reply.jumps).toEqual([410, 435]);
      expect(m.clip).toEqual(before);
      expect(model).not.toHaveBeenCalled();
      const other = await read("How about Hwei?", { ...m, now: 429, previous: reply.context });
      expect(other.answer).toContain("90g");
      expect(other.context.range).toEqual(reply.context.range);
    } finally {
      model.mockRestore();
    }
  });

  test("separates position evidence, total earnings and cash, including after a purchase", async () => {
    const m = replay();
    m.clip.tracks[1].source[20] = 2;
    m.clip.tracks[1].u[35] = 0.2;
    const result = await read("How much gold does Viktor get mid here?", m);
    expect(result.answer).toContain("46g");
    expect(result.answer).toContain("110g");
    expect(result.details.join(" ")).toContain("14g");
    expect((await read("How much gold does Viktor have at 7:00?", m)).answer).toContain("1,550g");
    expect((await read("Viktor unspent gold at 7:00", m)).answer).toContain("5g");
    expect((await read("Viktor gold between 6:50 and 7:00", m)).answer).toContain("60g");
  });

  test("missing gold and invalid times give an explanation, never invented rewards", async () => {
    const m = replay();
    m.clip.purses = [];
    expect((await read("Viktor gold gained here", m)).answer).toMatch(/missing|unavailable|no (recorded )?gold/i);
    await expect(read("Viktor gold at 20:00", m)).rejects.toThrow(/6:40/);
  });

  test("stats, timestamps, events and comparisons refer to the same replay", async () => {
    const m = replay();
    expect((await read("What items did Red mid have at 7:00?", m)).answer).toContain("Shoes");
    expect((await read("Analyze this play", m)).jumps).toContain(419);
    expect((await read("Where is Viktor here?", m)).answer).toContain("mid");
    expect((await read("What patch is this?", m)).answer).toContain("25.8");
    expect((await read("What is the dragon timer?", m)).answer).toContain("60s");
    expect((await read("Compare Hwei vs Viktor", m)).answer).toContain("1,490g");
    expect(area({ u: 0.1, v: 0.72 }, 0)).toBe("top");
    expect(area({ u: 0.28, v: 0.9 }, 1)).toBe("top");
  });

  test("a model-selected lookup uses local data", async () => {
    const query = { metrics: ["gain" as const], subjects: ["Viktor"], relative: "here" as const, lane: null, span: null, start: null, end: null };
    const model = vi.spyOn(api, "interpret").mockResolvedValue({ lookup: query, orders: [], seconds: null, question: null });
    try {
      const answer = await read("What did the mage bring in?", replay());
      expect(answer.answer).toContain("110g");
      expect(model).toHaveBeenCalledWith("What did the mage bring in?");
    } finally {
      model.mockRestore();
    }
  });

  test("a hypothetical remains a proposal until confirmed", async () => {
    const model = vi.spyOn(api, "interpret").mockResolvedValue({
      lookup: null, question: null, seconds: 45, orders: [
        { side: "blue", actors: ["mid"], target: "lane", lane: "top", hp: null, delay: null, shift: null },
      ],
    });
    try {
      const answer = await dispatch("What if Blue mid goes top instead?", replay());
      expect(answer.type).toBe("plan");
    } finally {
      model.mockRestore();
    }
  });
});

test("simple orders and objective edits also work offline, with confirmation", async () => {
  const model = vi.spyOn(api, "interpret").mockRejectedValue(new Error("offline"));
  try {
    const proposal = await dispatch("What if Blue mid goes top?", replay());
    if (proposal.type !== "plan") throw Error("Expected an editable order");
    expect(proposal.intent.orders[0]).toMatchObject({ side: "blue", actors: ["mid"], target: "lane", lane: "top" });
    const joint = await dispatch("Red mid take Herald while Blue mid push bot plates", replay());
    if (joint.type !== "plan") throw Error("Expected two orders");
    expect(joint.intent.orders.map((order) => order.target)).toEqual(["herald", "outer"]);
    expect(model).not.toHaveBeenCalled();
  } finally {
    model.mockRestore();
  }
});

test("a follow-up can change just the duration and ask for both mid laners", async () => {
  const m = replay();
  const first = await read("Viktor gold gained here", m);
  const change = await read("And the next 10 seconds?", { ...m, previous: first.context });
  expect(change.answer).toMatch(/Viktor.*60g/);
  const comparison = await read("Compare Viktor and Hwei gold gained here", m);
  expect(comparison.answer).toContain("20g");
  expect(comparison.answer).toContain("110g");
  expect(comparison.answer).toContain("90g");
});

test("a coach can inspect the hypothetical without changing orders", async () => {
  const reply = await read("Analyze this hypothetical", { ...replay(), projection: ["Blue mid holds", "100g projected"] });
  expect(reply.answer).toContain("100g projected");
  expect(reply.context.metrics).toEqual(["projection"]);
});

test("skipping a fight and pushing a lane is a single movement proposal", async () => {
  const m = replay();
  m.clip.players[0].champion = "Gnar";
  const res = await dispatch("what if gnar didnt fight and pushed mid", m);
  if (res.type !== "plan") throw new Error("Expected a movement order");
  expect(res.intent.orders).toHaveLength(1);
  expect(res.intent.orders[0]).toMatchObject({ actors: ["Gnar"], target: "lane", lane: "mid" });
});

test("the workflow asks for clarification when the interpreter cannot select a tool", async () => {
  const model = vi.spyOn(api, "interpret").mockResolvedValue({
    lookup: null, orders: [], seconds: null, question: "Which turret do you mean?",
  });
  try {
    await expect(dispatch("Can you do the thing we discussed?", replay())).rejects.toThrow("Which turret do you mean?");
    expect(model).toHaveBeenCalledTimes(1);
  } finally {
    model.mockRestore();
  }
});
