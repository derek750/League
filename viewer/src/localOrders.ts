import type { Clip, ScenarioIntent } from "./api";
import type { Instruction } from "./hypothetical";

/** A small grammar for direct orders with no provider. Decline anything we cannot
 * account for in full, so complex orders can use the same tool schema remotely. */
export function localOrders(clip: Clip, sentence: string): ScenarioIntent | null {
  const text = sentence.toLowerCase().trim().replace(/[?.!]+$/, "");
  if (/\b(what|how|who|where|when|why)\b/.test(text) && !/^what (?:if|happens if)\b/.test(text)) return null;
  const who = text.replace(/^(?:what if |what happens if |suppose |simulate |send |move |have )/, "");
  // "didn't fight and pushed mid" supplies one alternative movement order.
  const direct = who.replace(/\s+(?:didn['’]?t|doesn['’]?t|did not|does not) (?:fight|join (?:the )?fight) and (?:instead )?push(?:ed|es)? (?=(?:top|mid|bot|bottom)(?: lane)?$)/, " push ")
    .replace(/ (top|mid|bot|bottom) lane$/, " $1");
  const duration = direct.match(/(?:for |make (?:it|that) |duration )([1-9]\d?)\s*(?:s|seconds?)$/);
  const seconds = duration ? Number(duration[1]) : null;
  if (seconds && seconds > 90) return null;
  const rest = duration ? direct.slice(0, duration.index).trim() : direct;
  if (!rest && seconds != null) return { lookup: null, orders: [], seconds, question: null };
  const orders: Instruction[] = [];
  for (const clause of rest.split(/\s+(?:while|meanwhile)\s+|[;,]\s*/)) {
    let body = clause.trim();
    const time = body.match(/\s+(?:(?:after|in) )?(\d+)\s*(?:seconds?|s)(?: (earlier|later))?$/);
    if (time) body = body.slice(0, time.index);
    const change = time?.[2];
    // Accept both "inner mid turret" and "mid inner turret".
    body = body.replace(/\b(inner|outer) (top|mid|bot|bottom) (tower|turret)$/, "$2 $1 $3")
      .replace(/\b(?:tier[ -]?2|t2) (tower|turret)$/, "inner $1");
    body = body.replace(/\brift herald$/, "herald").replace(/\bbaron nashor$/, "baron");
    const parts = body.match(/^(.*?)\s+(?:(?:go(?:es)?|run(?:s)?|walk(?:s)?|rotate(?:s)?|move(?:s)?|push(?:es)?|attack(?:s|ing)?|hit(?:s|ting)?|take(?:s)?|do(?:es)?|to|leave(?:s)?)(?: to| for)?\s+)?(?:the )?(?:(top|mid|bot|bottom) )?((?:outer|inner)(?: tower| turret)?|plates?|top|mid|bot|bottom|dragon|drake|herald|baron|base|hold|holds|pin|map pin|leave|leaves)$/);
    if (!parts) return null;
    const [, group, line, objective] = parts;
    const color = group.match(/^(red|blue|our|their|enemy) /)?.[1];
    const literal = color === "blue" || color === "red" ? color : null;
    const side = color === "our" ? "us" : color === "their" || color === "enemy" ? "them" : literal;
    const actors: string[] = [];
    const groupText = group.replace(/^(red|blue|our|their|enemy) /, "");
    for (const name of groupText.split(/\s*(?:\band\b|\+)\s*/)) {
      const champion = clip.players.find((p) => p.champion.toLowerCase() === name);
      if (champion) actors.push(champion.champion);
      else if (/^(mid|support|sup|bot|jungle|jungler|jg|top|adc|all)$/.test(name)) actors.push(name === "jungler" ? "jungle" : name);
      else if (/^(bot duo|bot lane)$/.test(name)) actors.push("bot", "support");
      else if (!/^(they|them|him|her|he|she)$/.test(name)) return null;
    }
    const tower = /^(outer|inner|plate)/.test(objective);
    const laneText = tower ? line : objective;
    const lane = laneText === "bottom" ? "bot" : laneText;
    const target = tower ? objective.startsWith("inner") ? "inner" : "outer" : objective === "drake" ? "dragon" : objective === "map pin" ? "pin" :
      objective === "holds" ? "hold" : /^leave/.test(objective) ? "previous" :
        ["top", "mid", "bot", "bottom"].includes(objective) ? "lane" : objective;
    if ((!!line && !tower) || (tower && !lane)) return null;
    if (target === "previous" && !change) return null;
    orders.push({
      side: side ?? (actors.length ? "unspecified" : "previous"), actors,
      target: target as Instruction["target"], lane: tower || target === "lane" ? lane as Instruction["lane"] : null,
      shift: time && change ? Number(time[1]) * (change === "earlier" ? -1 : 1) : null,
      delay: time && !change ? Number(time[1]) : null, hp: null,
    });
  }
  return orders.length ? { orders, question: null, seconds, lookup: null } : null;
}
