/** Each player's gold, items and stats at one moment. Stats are an estimate: no runes, passives or buffs. */
import type { Clip } from "./api";

export type Purse = NonNullable<Clip["purses"]>[number];
type Bags = NonNullable<Clip["bags"]>[number];
type Numbers = Record<string, number>;
export type Stats = { hp: number; ad: number; ap: number; armor: number; mr: number; attackSpeed: number; haste: number; moveSpeed: number };

/** The last change at or before t, or -1. Times are in order. */
function lastAt(times: number[], t: number): number {
  let low = -1;
  let high = times.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (times[middle] <= t) low = middle;
    else high = middle - 1;
  }
  return low;
}

export function goldAt(purse: Purse | undefined, t: number): { earned: number; money: number } | null {
  const i = purse ? lastAt(purse.t, t) : -1;
  return i < 0 ? null : { earned: purse!.earned[i], money: Math.max(0, purse!.money[i]) };
}

/** A team's gold, or null unless every player's is known. */
export function teamGold(clip: Clip, team: "us" | "them", t: number): number | null {
  const found = clip.players.flatMap((p, i) => (p.team === team ? [goldAt(clip.purses?.[i], t)] : []));
  return found.length && found.every(Boolean) ? found.reduce((sum, g) => sum + g!.earned, 0) : null;
}

export const bagAt = (bags: Bags | undefined, t: number): string[] => (bags ? bags[lastAt(bags.map((b) => b.t), t)]?.items ?? [] : []);

/** Riot's level curve: a stat's growth is smaller early and larger late. */
const grown = (level: number): number => (level - 1) * (0.7025 + 0.0175 * (level - 1));

export function statsAt(base: Numbers | undefined, level: number, items: string[], facts: Clip["items"]): Stats | null {
  if (!base || base.hp === undefined) return null;
  const bonus: Numbers = {};
  for (const name of items) {
    for (const [stat, value] of Object.entries(facts?.[name]?.stats ?? {})) bonus[stat] = (bonus[stat] ?? 0) + value;
  }
  const at = (stat: string) => base[stat] + base[`${stat}perlevel`] * grown(level);
  const added = (stat: string) => bonus[stat] ?? 0;
  return {
    hp: at("hp") + added("hp"),
    ad: at("attackdamage") + added("ad"),
    ap: added("ap"),
    armor: at("armor") + added("armor"),
    mr: at("spellblock") + added("mr"),
    attackSpeed: base.attackspeed * (1 + (base.attackspeedperlevel * grown(level) + added("attack_speed_pct")) / 100),
    haste: added("haste"),
    moveSpeed: (base.movespeed + added("move_speed")) * (1 + added("move_speed_pct") / 100),
  };
}

export const statsLine = (s: Stats): string =>
  `${Math.round(s.hp)} HP, ${Math.round(s.ad)} AD, ${Math.round(s.ap)} AP, ${Math.round(s.armor)} armor, ${Math.round(s.mr)} MR, ` +
  `${s.attackSpeed.toFixed(2)} attack speed, ${Math.round(s.haste)} haste, ${Math.round(s.moveSpeed)} move speed`;

export const thousands = (gold: number): string => `${(gold / 1000).toFixed(1)}k`;

export type Slot = { name: string; count: number };

const TRINKETS = new Set(["Stealth Ward", "Oracle Lens", "Farsight Alteration"]);
const STACKS = new Set(["Control Ward", "Health Potion"]);
/** Quest trackers take no slot, and an elixir is drunk as it is bought. */
const SLOTLESS = /Quest|^Elixir/;

/** Six item slots and the trinket. More than six means a part wasn't cleared, so the cheapest go. */
export function slotsOf(items: string[], facts: Clip["items"]): { slots: Slot[]; trinket: string | null } {
  const slots: Slot[] = [];
  let trinket: string | null = null;
  for (const name of items) {
    if (TRINKETS.has(name)) trinket = name;
    else if (!SLOTLESS.test(name)) {
      const stack = STACKS.has(name) ? slots.find((s) => s.name === name) : undefined;
      if (stack) stack.count++;
      else slots.push({ name, count: 1 });
    }
  }
  const worth = (s: Slot) => facts?.[s.name]?.gold ?? 0;
  while (slots.length > 6) slots.splice(slots.indexOf(slots.reduce((a, b) => (worth(b) < worth(a) ? b : a))), 1);
  return { slots, trinket };
}
