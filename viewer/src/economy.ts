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

function itemBonuses(items: string[], facts: Clip["items"]): Numbers {
  const bonus: Numbers = {};
  for (const name of items) {
    for (const [stat, value] of Object.entries(facts?.[name]?.stats ?? {})) bonus[stat] = (bonus[stat] ?? 0) + value;
  }
  return bonus;
}

function walkingSpeed(base: number | undefined, bonus: Numbers): number | null {
  if (base == null || !Number.isFinite(base) || base <= 0) return null;
  const raw = (base + (bonus.move_speed ?? 0)) * (1 + (bonus.move_speed_pct ?? 0) / 100);
  if (!Number.isFinite(raw) || raw <= 0) return null;
  // Movement speed soft caps apply after flat and percentage item bonuses.
  if (raw > 490) return 475 + (raw - 490) * 0.5;
  if (raw > 415) return 415 + (raw - 415) * 0.8;
  if (raw < 220) return 110 + raw * 0.5;
  return raw;
}

export function movementSpeedAt(clip: Clip, slot: number, at: number): number | null {
  const items = bagAt(clip.bags?.[slot], at);
  return walkingSpeed(clip.players[slot].base?.movespeed, itemBonuses(items, clip.items));
}

export function statsAt(base: Numbers | undefined, level: number, items: string[], facts: Clip["items"]): Stats | null {
  if (!base || base.hp === undefined) return null;
  const bonus = itemBonuses(items, facts);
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
    moveSpeed: walkingSpeed(base.movespeed, bonus) ?? NaN,
  };
}

/** A patch as Riot's notes name it: the data and the game files say 16.17 where the notes say 26.17. */
export const patchName = (patch: string): string => patch.replace(/^1([56])\./, "2$1.");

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
