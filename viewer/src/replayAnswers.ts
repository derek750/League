/** Read-only replay tools. All joins are by slot and game second, including across edits to a drawing. */
import type { Clip, ReplayQuery, Team } from "./api";
import { bagAt, goldAt, patchName, statsAt, teamGold } from "./economy";
import { describe, IN_FEED } from "./hud/Feed";
import { clock, hudAt, OBSERVED, seenAt, timersAt, TIMER_NAME, type Spot } from "./playback";

type Metric = ReplayQuery["metrics"][number];
export type Window = { from: number; to: number };
export type Reply = {
  answer: string;
  details: string[];
  jumps: number[];
  context: { slots: number[]; range: Window; metrics: Metric[]; lane: ReplayQuery["lane"] };
};
export type Moment = { clip: Clip; now: number; scene: Window; previous?: Reply["context"]; projection?: string[] };
const number = (n: number) => Math.round(n).toLocaleString("en-US");
const label = (range: Window) => range.from === range.to ? clock(range.to) : clock(range.from) + "–" + clock(range.to);
const normalize = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
const roles: Record<string, string> = { adc: "bot", bottom: "bot", jg: "jungle", jgl: "jungle", sup: "support", middle: "mid" };
const sideWords = /\b(blue|red|our|us|their|enemy|opposing|them)\b/i;

function select(clip: Clip, raw: string, previous?: Reply["context"]): number[] {
  if (/^(previous|he|she|him|her|they|them again|that player)$/i.test(raw)) return previous?.slots ?? [];
  const side = raw.match(sideWords)?.[1].toLowerCase();
  const key = normalize(raw.replace(sideWords, "").replace(/team[’']s/i, ""));
  const matches = clip.players.flatMap((player, slot) => {
    if (side && ![clip[player.team].side, ...(player.team === "us" ? ["us", "our"] : ["them", "their", "enemy", "opposing"])].includes(side)) return [];
    const team = normalize(clip[player.team].name);
    const champ = normalize(player.champion);
    const role = roles[key] ?? key;
    const name = normalize(player.name ?? "");
    return key === "" || key === "team" || key === "all" || team === key || champ === key || name === key ||
      role === player.role || key === champ + player.role || key === player.role + champ ? [slot] : [];
  });
  if (!matches.length) throw new Error("I can’t find “" + raw + "” in this replay. Try a champion or a side and role.");
  if (matches.length > 1 && key && key !== "team" && key !== "all" && !clip.players.some((p) => normalize(clip[p.team].name) === key)) {
    throw new Error("Which " + raw + "? " + matches.map((i) => clip[clip.players[i].team].side + " " + clip.players[i].champion).join(" or ") + "?");
  }
  return matches;
}

function timeRange(q: ReplayQuery, m: Moment, interval: boolean): Window {
  const { clip, scene, now, previous } = m;
  const span = q.span ?? ((previous ? previous.range.to - previous.range.from : 0) || 30);
  let from = q.start ?? now;
  let to = q.end ?? from;
  if (q.relative === "previous" && previous && q.start == null && q.end == null) {
    ({ from, to } = previous.range);
  } else if (q.relative === "game") {
    from = clip.start; to = clip.end;
  } else if (q.relative === "scene") {
    from = scene.from; to = Math.min(scene.to, clip.end);
  } else if (q.relative === "before") {
    to = q.end ?? q.start ?? now;
    from = to - span;
  } else if (q.relative === "after" || q.span != null) {
    to = from + span;
  } else if (interval && q.end == null) {
    to = Math.min(clip.end, from < scene.to && from >= scene.from ? scene.to : from + 30);
  }
  if (from < clip.start || to > clip.end || to < from) {
    throw new Error("Choose a time between " + clock(clip.start) + " and " + clock(clip.end) + ".");
  }
  return { from, to };
}

// Same map frame and lane boundaries as geometry.lane_zone. Reflecting the map
// swaps the bases, so restore the recording's orientation before naming a lane.
export function area(spot: Spot, view: Clip["view"]) {
  const x = (view ? 1 - spot.v : spot.u) * 15350 - 250;
  const y = (view ? 1 - spot.u : spot.v) * 15350 - 250;
  if (x + y < 5200 || x + y > 24500) return "base";
  if (Math.abs(x - y) < 1500) return "mid";
  if ((x < 2200 && y > 4000) || (y > 12650 && x < 10850)) return "top";
  if ((y < 2200 && x > 4000) || (x > 12650 && y < 10850)) return "bot";
  return "jungle";
}

function goldLine(clip: Clip, slot: number, range: Window, metric: Metric, lane: ReplayQuery["lane"], details: string[]) {
  const who = clip.players[slot].champion;
  const purse = clip.purses?.[slot];
  const a = goldAt(purse, range.from), b = goldAt(purse, range.to);
  if (!purse || !b || (!a && metric === "gain")) return who + " · missing gold record for " + label(range) + ".";
  if (metric === "wallet") return who + " has " + number(b.money) + "g to spend at " + clock(range.to) + ".";
  if (metric === "gold") return who + " has earned " + number(b.earned) + "g by " + clock(range.to) + " (" + number(b.money) + "g unspent).";
  if (!a || range.to === range.from) return who + " · choose a longer window to measure income.";
  const delta = b.earned - a.earned;
  if (delta < 0) return who + " · recorded gold reset in this window. Try a smaller range.";
  details.push(who + " · " + number(a.earned) + "g → " + number(b.earned) + "g total earned. " + number(b.money) + "g unspent at " + clock(range.to) + ".");
  const total = who + " earned " + number(delta) + "g from " + label(range) + ".";
  if (!lane) return total;
  const track = clip.tracks[slot];
  let located = 0, unknown = 0;
  const changes: string[] = [];
  for (let i = 1; i < purse.t.length; i++) {
    const t = purse.t[i];
    if (t <= range.from || t > range.to) continue;
    const gain = purse.earned[i] - purse.earned[i - 1];
    if (gain === 0) continue;
    const j = t - clip.start;
    const u = track?.u[j], v = track?.v[j];
    if (track?.source[j] !== OBSERVED || u == null || v == null || !track.alive[j]) unknown += gain;
    else if (area({ u, v }, clip.view) === lane) {
      located += gain;
      changes.push(clock(t) + " +" + number(gain) + "g");
    }
  }
  details.push("Gold changes include passive income and shared rewards. The replay doesn’t label the source of each payment.");
  if (changes.length) details.push("Recorded changes in " + lane + " · " + changes.slice(0, 12).join(", ") + (changes.length > 12 ? "…" : ""));
  if (unknown) details.push(number(unknown) + "g changed without a confirmed live position.");
  if (unknown === delta && delta > 0) return total + " There are no confirmed " + lane + " positions for those payments.";
  const anywhere = delta !== located ? " " + number(delta) + "g overall." : "";
  return who + " gained " + number(located) + "g while observed " + lane + " (" + label(range) + ")." + anywhere;
}

function scoreboard(clip: Clip, at: number) {
  const state = hudAt(clip.hud, at);
  const rows = (["us", "them"] as const).map((side) => {
    const h = state[side];
    return clip[side].side + " · " + h.kills + " kills, " + h.plates + " plates, " + h.towers + " towers, " +
      h.dragons.length + " dragons, " + h.heralds + " Herald, " + h.barons + " Baron";
  });
  return rows.join("\n");
}

function advantage(clip: Clip, time: number) {
  const blue: Team = clip.us.side === "blue" ? "us" : "them";
  const a = teamGold(clip, blue, time), b = teamGold(clip, blue === "us" ? "them" : "us", time);
  if (a == null || b == null) return "Team gold is incomplete at " + clock(time) + ".";
  const lead = a === b ? "Even" : (a > b ? "Blue" : "Red") + " leads by " + number(Math.abs(a - b)) + "g";
  return clock(time) + " · " + lead + " (Blue " + number(a) + "g, Red " + number(b) + "g).";
}

export function answerReplay(q: ReplayQuery, m: Moment): Reply {
  const { clip, previous } = m;
  const metrics = [...new Set(q.metrics)];
  if (!metrics.length) throw new Error("What would you like to check in this replay?");
  const interval = metrics.some((k) => ["gain", "analysis", "events"].includes(k));
  const range = timeRange(q, m, interval);
  const { from, to } = range;
  const reuse = q.relative === "previous" || q.subjects.includes("previous");
  const subjects = q.subjects.length ? q.subjects : reuse && previous ? ["previous"] : [];
  if (subjects.includes("previous") && !previous?.slots.length) throw new Error("Who do you mean? Give a champion name or team and role.");
  const slots = [...new Set(subjects.flatMap((s) => select(clip, s, previous)))];
  const lane = q.lane ?? (q.relative === "previous" && interval ? previous?.lane ?? null : null);
  const answers: string[] = [], details: string[] = [];
  const jumps = new Set<number>([from, to]);
  const hud = hudAt(clip.hud, to);
  const events = clip.events.filter((e) => e.t >= from && e.t <= to && IN_FEED(e) &&
    (!slots.length || slots.some((i) => e.actor === i || e.target === i || e.assists.includes(i))) &&
    (!lane || (e.u != null && e.v != null && area({ u: e.u, v: e.v }, clip.view) === lane)));
  const individual = slots.length === 2;
  if (individual && (metrics.includes("compare") || metrics.includes("gain") || metrics.includes("gold"))) {
    const [first, second] = slots;
    const total = (slot: number) => {
      const record = clip.purses?.[slot];
      const a = goldAt(record, from), b = goldAt(record, to);
      return b && a ? b.earned - (metrics.includes("gain") ? a.earned : 0) : null;
    };
    const left = total(first), right = total(second);
    if (left != null && right != null) {
      const lead = left === right ? "Even" : clip.players[left > right ? first : second].champion + " +" + number(Math.abs(left-right)) + "g";
      answers.push(lead + (metrics.includes("gain") ? " in total income · " + label(range) : " total gold lead · " + clock(to)));
    }
  }
  for (const metric of metrics) {
    if (metric === "help") {
      answers.push("Ask about gold, items, levels, KDA, positions, objectives or recent plays. Try “Who gained the most here?” or “What if Blue mid rotates instead?”");
    } else if (metric === "projection") {
      answers.push(m.projection?.length ? m.projection.join("\n") : "Describe the change you want to test first.");
    } else if (metric === "patch") {
      answers.push(clip.game.patch ? "Played on " + patchName(clip.game.patch) + "." : "Game patch unavailable.");
    } else if (metric === "lead" || metric === "summary") {
      answers.push(advantage(clip, to));
      if (metric === "summary") answers.push(scoreboard(clip, to));
    } else if (metric === "timers") {
      const timers = timersAt(clip, to).map((x) => (TIMER_NAME[x.kind] ?? x.kind) + " in " + x.left + "s");
      answers.push(clock(to) + " · " + (timers.join(", ") || "No recorded countdowns running."));
    } else if (metric === "objectives") {
      answers.push(clock(to) + "\n" + scoreboard(clip, to));
    } else if (metric === "analysis" || metric === "events") {
      if (metric === "analysis") {
        answers.push(advantage(clip, from), advantage(clip, to));
        const swing = (side: Team) => {
          const a = teamGold(clip, side, from), b = teamGold(clip, side, to);
          return a == null || b == null ? null : b - a;
        };
        const us = swing("us"), them = swing("them");
        if (us != null && them != null && us !== them) {
          const winner = us > them ? "us" : "them";
          answers.push(clip[winner].name + " gained " + number(Math.abs(us - them)) + "g more during this play.");
        }
      }
      answers.push(events.length ? events.slice(-8).map((e) => {
        jumps.add(e.t);
        return clock(e.t) + " · " + describe(clip, e);
      }).join("\n") : "No matching events in the feed from " + label(range) + ".");
      if (events.length > 8) details.push("Showing the last 8 of " + events.length + " events.");
      if (metric === "analysis") {
        const gains = clip.players.flatMap((p, i) => {
          if (slots.length && !slots.includes(i)) return [];
          const a = goldAt(clip.purses?.[i], from), b = goldAt(clip.purses?.[i], to);
          return a && b ? [{ who: p.champion, gold: b.earned - a.earned }] : [];
        }).sort((a, b) => b.gold - a.gold);
        if (gains.length) answers.push("Most gold in this window · " + gains[0].who + " +" + number(gains[0].gold) + "g.");
      }
    } else {
      if (!slots.length && metric === "gold") { answers.push(advantage(clip, to)); continue; }
      if (!slots.length && metric !== "gain") throw new Error("Which champion? Try a name or a role like Blue mid.");
      const selected = slots.length ? slots : clip.players.map((_, slot) => slot);
      for (const i of selected) {
        const p = clip.players[i], score = hud.players[i], record = clip.purses?.[i];
        const name = p.champion;
        if (metric === "gain" || metric === "wallet" || metric === "gold") {
          answers.push(goldLine(clip, i, range, metric, lane, details));
        } else if (metric === "items") {
          const items = bagAt(clip.bags?.[i], to);
          answers.push(name + " at " + clock(to) + " · " + (items.length ? items.join(", ") : "No items recorded."));
        } else if (metric === "score" || metric === "level") {
          answers.push(name + " · Level " + score.level + " at " + clock(to) + " · " + [score.kills, score.deaths, score.assists].join("/") + " KDA.");
        } else if (metric === "stats") {
          const stats = statsAt(p.base, score.level, bagAt(clip.bags?.[i], to), clip.items);
          answers.push(stats ? name + " · " + Math.round(stats.ad) + " AD, " + Math.round(stats.ap) + " AP, " +
            stats.attackSpeed.toFixed(2) + " autos/s, " + Math.round(stats.moveSpeed) + " move speed, " + Math.round(stats.armor) + " armor (estimated)." : "No champion stats available for " + name + ".");
        } else if (metric === "position") {
          const position = seenAt(clip.tracks[i], to - clip.start, clip.walk);
          const where = position.kind === "here" ? area(position.spot, clip.view) + (position.observed ? "" : " (estimated)") :
            position.kind === "dead" ? "dead" : "position unknown";
          answers.push(name + " · " + where + " at " + clock(to) + ".");
        } else if (metric === "compare") {
          const gold = goldAt(record, to);
          answers.push(name + " · level " + score.level + ", " + (gold ? number(gold.earned) + "g earned" : "gold unknown") +
            ", " + [score.kills, score.deaths, score.assists].join("/") + " at " + clock(to) + ".");
        }
      }
    }
  }
  if (!answers.length) throw new Error("I couldn't find a matching player or event in this recording.");
  return { answer: answers.join("\n"), details: [...new Set(details)], jumps: [...jumps].sort((a,b) => a-b), context: { slots, range, metrics, lane } };
}
