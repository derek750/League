import type { Clip } from "./api";
import { bagAt, patchName, statsAt } from "./economy";
import { hudAt } from "./playback";

export type Monster = "herald" | "dragon" | "baron";
export type Fighter = { ad: number; ap: number; attackSpeed: number; moveSpeed: number; melee: boolean };
export type Health = { tower?: boolean; inner?: boolean; oldPlates?: boolean; max: number; armor: number; mr: number; level?: number; thresholds: number[]; gold: number; xp: number };

// 26.1 changed both turret segments and monster growth. Keep coverage explicit.
// See docs/simulation_agent.md for the sources and modeled effects.
export function rulesFor(patch: string | null) {
  if (patch && /^25\.(9|1[0-9]|2[0-4])(?:\.|$)/.test(patchName(patch))) return { minor: 0 };
  const version = patch && patchName(patch).match(/^26\.([1-4])(?:\.|$)/);
  return version ? { minor: Number(version[1]) } : null;
}

export function outerAt(t: number, legacy = false, hp = 5000): Health {
  if (legacy) {
    const plated = t < 840;
    const lost = Math.min(4, Math.floor((5000 - hp) / 1000));
    const resistance = plated ? 15 + 50 * lost : 40;
    return {
      max: 5000, armor: resistance, mr: resistance, thresholds: plated ? [4000, 3000, 2000, 1000, 0] : [],
      gold: plated ? 125 : 0, xp: 0, tower: true, oldPlates: plated,
    };
  }
  const decay = Math.min(4, Math.max(0, Math.floor(t / 60) - 10));
  const resistance = 60 - 15 * decay;
  return {
    tower: true, max: 9000, armor: resistance, mr: resistance, thresholds: [8100, 6750, 4950, 2700, 0],
    gold: 120 - 10 * decay, xp: 0,
  };
}

// Inner turrets have their own thresholds and keep their base resistances.
export function innerRulesFor(patch: string | null) {
  const version = patch && patchName(patch).match(/^26\.([1-9])(?:\.|$)/);
  return version ? { minor: Number(version[1]) } : null;
}

// The 26.1 epic monster profiles also apply on the later verified patches.
export const monsterRulesFor = innerRulesFor;

export function innerTurret(): Health {
  return { tower: true, inner: true, max: 5000, armor: 60, mr: 60, thresholds: [4500, 3750, 2750, 1500, 0], gold: 120, xp: 0 };
}

export function monsterAt(kind: Monster, average: number): Health {
  const [minimum, base, growth, gold, xp] = {
    herald: [9, 7000, 700, 100, 240],
    dragon: [6, 3625, 375, 75, 0],
    baron: [11, 16300, 170, 0, 0],
  }[kind];
  const level = Math.max(minimum, Math.min(18, Math.round(average)));
  const n = level - 1;
  const scale = n * (0.7025 + 0.0175 * n);
  return {
    level, max: Math.round(base + growth * scale), armor: 34 + 8 * scale, mr: 32 + 4 * scale,
    thresholds: [], gold, xp: kind === "dragon" ? 160 + 20 * (level - 6) : xp,
  };
}

export function fighterAt(clip: Clip, slot: number, at: number): Fighter | null {
  const base = clip.players[slot].base;
  const level = hudAt(clip.hud, at).players[slot]?.level;
  if (!base || !level || !clip.stats_patch || !base.attackrange) return null;
  const items = bagAt(clip.bags?.[slot], at);
  const stats = statsAt(base, level, items, clip.items);
  if (!stats || ![stats.ad, stats.attackSpeed, stats.moveSpeed].every((x) => Number.isFinite(x) && x > 0)) return null;
  return { ...stats, melee: base.attackrange < 300 };
}

export function autoDamage(who: Fighter, target: Health, bonus = 0) {
  const tower = !!target.tower;
  const factor = target.oldPlates ? (who.melee ? 1 : 0.83) : who.melee && (target.inner || target.max === 9000) ? 1.2 : 1;
  const raw = tower ? (who.ad + 0.6 * who.ap) * factor : who.ad;
  return raw * 100 / (100 + target.armor + bonus);
}

export type Attacker = { name: string; arrive: number; stats: Fighter };

// Resolve individual swings in time order. Defensive stacks and the plate payout
// depend on the impact time, even if walking took us across a minute boundary.
export function attacks(target: Health, attackers: Attacker[], start: number, seconds: number, hp: number, minor: number) {
  const opening = hp;
  const events: { t: number; name: string; damage: number; hp: number; gold: number; plate: boolean }[] = [];
  const hits = attackers.map((a) => a.arrive);
  const buffs: number[] = [];
  const plates = target.thresholds.filter((value) => value < hp);
  const perHit = new Map<string, number>();
  while (hp > 0 && hits.length) {
    const t = Math.min(...hits);
    if (t > seconds) break;
    const i = hits.indexOf(t);
    const { name, stats } = attackers[i];
    const tower = !!target.tower;
    const strength = tower && !target.inner ? outerAt(start + t, minor === 0, hp) : target;
    const nearby = attackers.filter((a) => a.arrive <= t).length;
    const stack = minor === 0 ? 25 * (nearby - 1) : minor < 3 ? 20 * nearby : 30 + 5 * (nearby - 1);
    const extra = strength.thresholds.length ? buffs.filter((until) => t < until).length * stack : 0;
    const amount = autoDamage(stats, strength, extra);
    if (!perHit.has(name)) perHit.set(name, amount);
    const damage = Math.min(hp, amount);
    hp -= damage;
    let gold = 0;
    let plate = false;
    while (strength.thresholds.length && plates.length && hp <= plates[0]) {
      plates.shift();
      plate = true;
      gold += strength.gold;
      if (minor === 0) buffs.fill(t + 20);
      buffs.push(t + 20);
    }
    if (!tower && hp === 0) gold = target.gold;
    events.push({ t, name, damage, hp, gold, plate });
    hits[i] += 1 / stats.attackSpeed;
  }
  return { opening, hp, events, perHit, gold: events.reduce((sum, e) => sum + e.gold, 0) };
}
