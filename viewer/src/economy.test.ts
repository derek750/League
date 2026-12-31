import { describe, expect, it } from "vitest";
import { bagAt, goldAt, slotsOf, statsAt } from "./economy";

const base = {
  hp: 600, hpperlevel: 100, attackdamage: 60, attackdamageperlevel: 3, armor: 30, armorperlevel: 4,
  spellblock: 30, spellblockperlevel: 2, attackspeed: 0.625, attackspeedperlevel: 2, movespeed: 325,
};

describe("economy", () => {
  it("holds the last gold until it changes, and says nothing before the first", () => {
    const purse = { t: [10, 20], earned: [500, 620], money: [-300, 40] };
    expect(goldAt(purse, 9)).toBeNull();
    expect(goldAt(purse, 19.5)).toEqual({ earned: 500, money: 0 });
    expect(goldAt(purse, 20)).toEqual({ earned: 620, money: 40 });
  });

  it("carries the items of the last change", () => {
    const bags = [{ t: 0, items: ["Boots"] }, { t: 30, items: [] }];
    expect([bagAt(bags, 29), bagAt(bags, 30), bagAt([], 5)]).toEqual([["Boots"], [], []]);
  });

  it("fills six slots, keeps the trinket apart and drops the cheapest beyond six", () => {
    const facts = Object.fromEntries(["A", "B", "C", "D", "E", "F", "G"].map((n, i) => [n, { gold: 100 * (i + 1), stats: {} }]));
    const { slots, trinket } = slotsOf(["A", "Oracle Lens", "B", "C", "D", "E", "F", "G", "Elixir of Iron", "Top Lane Quest"], facts);
    expect([slots.map((s) => s.name), trinket]).toEqual([["B", "C", "D", "E", "F", "G"], "Oracle Lens"]);
    expect(slotsOf(["Control Ward", "Control Ward"], {}).slots).toEqual([{ name: "Control Ward", count: 2 }]);
  });

  it("adds level growth and items to the base stats", () => {
    const items = { Sword: { gold: 350, stats: { ad: 10 } }, Boots: { gold: 300, stats: { move_speed: 25 } } };
    expect(statsAt(base, 1, [], items)).toMatchObject({ hp: 600, ad: 60, moveSpeed: 325 });
    // At level 18 the growth is exactly 17 steps.
    expect(statsAt(base, 18, ["Sword", "Sword", "Boots"], items)).toMatchObject({ hp: 2300, ad: 131, moveSpeed: 350 });
    expect(statsAt({}, 1, [], items)).toBeNull();
  });

  it("applies move speed soft caps after flat and percent bonuses", () => {
    const items = { Boots: { gold: 900, stats: { move_speed: 50 } }, Wind: { gold: 900, stats: { move_speed_pct: 25 } } };
    expect(statsAt({ ...base, movespeed: 350 }, 1, ["Boots", "Wind"], items)?.moveSpeed).toBe(480);
  });

});
