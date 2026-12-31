import { Annotation, END, START, StateGraph } from "@langchain/langgraph/web";
import { localOrders } from "./localOrders";
import { api, type Clip, type ReplayQuery, type ScenarioIntent } from "./api";
import { answerReplay, type Moment, type Reply } from "./replayAnswers";

type Metric = ReplayQuery["metrics"][number];
const clean = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");

// Common lookups work offline. Only interpret a new request here when we can
// determine the tool, subject and time. Leave edits and more complex wording to the model.
function subjects(clip: Clip, text: string): string[] {
  const found: string[] = [];
  const words = " " + text.replace(/[^a-z0-9]+/g, " ") + " ";
  for (const player of clip.players) {
    const names = [player.champion, player.name].filter(Boolean);
    if (names.some((name) => {
      const normal = name.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      return normal.length >= 2 && (words.includes(" " + normal + " ") || words.includes(" " + clean(normal) + " "));
    })) {
      if (!found.includes(player.champion)) found.push(player.champion);
    }
  }
  if (!found.length) {
    for (const side of ["us", "them"] as const) {
      const team = clip[side].name.toLowerCase();
      if (team.length > 1 && words.includes(" " + team + " ")) found.push(clip[side].side);
    }
  }
  if (found.length) return found;
  for (const m of text.matchAll(/\b(blue|red|our|their|enemy)(?:\s+(?:team(?:'s)?\s+)?(top|mid|middle|bot|adc|support|jungle|jg)\b)?/g)) {
    found.push(m[0].replace(/team(?:'s)? /, ""));
  }
  if (!found.length && /\b(him|her|them|he|she|his|they|previous player)\b/.test(text)) found.push("previous");
  return found;
}

export function quickQuery(sentence: string, m: Moment): ReplayQuery | null {
  const text = sentence.toLowerCase().trim().replace(/[’]/g, "'");
  if (m.projection && /\b(hypothetical|simulated|simulation|projected|projection|in (this|the) (plan|scenario)|would (that|this|we|they))\b/.test(text)
    && /^(how|what (?!if|happens if)|show|analy[sz]e|review|explain|compare|summari[sz]e)/.test(text)) {
    return { metrics: ["projection"], subjects: [], relative: "scene", start: null, end: null, span: null, lane: null };
  }
  if (/\b(what if|what happens if|suppose|imagine|hypothetical|simulate|send|move|order|should|could|would|instead|pretend|assume|delay|rotate|earlier|later)\b/.test(text)) return null;
  if (/\b(minions?|cs|last hits?|creep score|xp|damage dealt|experience|dps|gpm)\b/.test(text)) return null;
  const previous = m.previous;
  const people = subjects(m.clip, text);
  const follow = !!previous && /^(and |what about|how about|same |now compare|instead of|how much of that|what did (he|she|they)|why\b)/.test(text);
  const matches = [...text.matchAll(/\b(\d{1,3}):([0-5]\d)\b/g)].map((x) => +x[1] * 60 + +x[2]);
  if (matches.length > 2 || /\b\d+:\d+\b/.test(text) && !matches.length) return null;
  const duration = text.match(/\b(\d+)\s*(s|seconds?|secs?|min|mins|minutes?)\b/);
  const span = duration ? +duration[1] * (duration[2].startsWith("m") ? 60 : 1) : null;
  let relative: ReplayQuery["relative"] = "here";
  if (/\b(last|past|previous|prior|before)\b/.test(text) && (duration || /\bbefore\b/.test(text))) relative = "before";
  else if (/\b(next|after|following|from now)\b/.test(text) && (duration || matches.length)) relative = "after";
  else if (/\b(whole game|entire game|full game|by the end of the game)\b/.test(text)) relative = "game";
  else if (/\b(clip|scene|window|this play|this fight)\b/.test(text)) relative = "scene";
  else if (previous && !matches.length && !span && (follow || /\b(that time|same time|that window)\b/.test(text))) relative = "previous";
  const metrics: Metric[] = [];
  const laneText = text.replace(/\b(blue|red|our|their|enemy) (mid|bot|top)\b/g, "");
  const laneName = laneText.match(/\b(mid(?:dle)?|top|bot(?:tom)?)\b/)?.[1];
  const lane = laneName?.startsWith("mid") ? "mid" : laneName === "top" ? "top" : laneName ? "bot" : null;
  const overTime = span != null || matches.length > 1 || ["scene", "game"].includes(relative);
  if (/\b(simulated|projected|hypothetical damage|forecast|projection|in the plan|would that|in this scenario)\b/.test(text)) metrics.push("projection");
  else if (/\b(gold|income|money|earn(?:ed|s)?|gained|richer|ahead|lead|gap|wallet|gpm)\b/.test(text)) {
    if (/\b(spend|spent|unspent|wallet|available|cash|in (?:the )?bank|holding|pocket)\b/.test(text) && !/\bspent (?:in|during|on)\b/.test(text)) metrics.push("wallet");
    else if (/\b(ahead|lead|gap|richer|difference|behind)\b/.test(text) && people.length < 2) metrics.push("lead");
    else if (overTime || lane || /\b(gets?|getting|gain(?:s|ed)?|made|make|during|from|here|this wave|since|earned here)\b/.test(text)) metrics.push("gain");
    else metrics.push("gold");
  }
  if (/\b(items?|inventory|build|carrying|bought|gear|boots)\b/.test(text)) metrics.push("items");
  if (/\b(level|lvl)\b/.test(text)) metrics.push("level");
  if (/\b(kda|score|kills|deaths|assists)\b/.test(text) && people.length) metrics.push("score");
  if (/\b(where (is|was|are|were)|position|location)\b/.test(text) && people.length) metrics.push("position");
  if (/\b(stats|attack speed|attack damage|move speed|armor|ad|ap)\b/.test(text)) metrics.push("stats");
  if (/\b(compare|versus|vs|ahead|difference|richer|behind)\b/.test(text) && people.length >= 2 && !metrics.length) metrics.push("compare");
  if (/\b(next (dragon|herald|baron|objective)|timer|timers|spawns?|respawns?|when is|how long until|when does .*spawn)\b/.test(text)) metrics.push("timers");
  if (/\b(what happened|who died|who killed|who got|who took|what did .* do|recent events|kill feed|action feed)\b/.test(text)) metrics.push("events");
  if (/\b(objectives?|towers|plates|grubs|dragons|barons)\b/.test(text) && !metrics.length) metrics.push("objectives");
  if (/\b(why|analy[sz]e|break down|review|what went wrong|who won this|who benefits|worth it|explain this)\b/.test(text)) metrics.push("analysis");
  if (/\b(patch|version)\b/.test(text)) metrics.push("patch");
  if (/\b(summarize|summarise|game state|scoreboard|whats happening|what's happening)\b/.test(text)) metrics.push("summary");
  if (/^(hi|hello|help|what can you do)[!?. ]*$/.test(text)) metrics.push("help");
  if (/\b(who (?:made|got|gained|earned|gains|gets) (?:the )?most|most gold|biggest gain)\b/.test(text)) {
    metrics.splice(0, metrics.length, "analysis");
  }
  if (!metrics.length && previous && (follow || matches.length || span || /^and\b/.test(text))) metrics.push(...previous.metrics);
  if (!metrics.length) return null;
  const focus = people.length ? people : previous && (follow || matches.length || span || /\b(that|his|her|those|them)\b/.test(text)) ? ["previous"] : [];
  if (!focus.length && metrics.some((k) => ["items", "position", "score", "stats", "level", "wallet", "compare"].includes(k))) return null;
  return { metrics, subjects: focus, relative, start: matches[0] ?? null, end: matches[1] ?? null, span, lane };
}

export type Response = { type: "reply"; reply: Reply } | { type: "plan"; intent: ScenarioIntent };

const WorkflowState = Annotation.Root({
  text: Annotation<string>,
  intent: Annotation<ScenarioIntent | null>,
  result: Annotation<Response>,
});
const ReplayContext = Annotation.Root({ moment: Annotation<Moment> });
type State = typeof WorkflowState.State;

function route({ intent }: State) {
  if (intent?.lookup) return "answer";
  return intent?.question || !intent || (!intent.orders.length && intent.seconds == null) ? "clarify" : "propose";
}

const workflow = new StateGraph(WorkflowState, ReplayContext)
  .addNode("read_locally", ({ text }, { context }) => {
    const moment = context!.moment;
    const orders = localOrders(moment.clip, text);
    if (orders) return { intent: orders };
    const lookup = quickQuery(text, moment);
    return { intent: lookup ? { lookup, orders: [], seconds: null, question: null } : null };
  })
  .addNode("interpret", async ({ text }) => ({ intent: await api.interpret(text) }))
  .addNode("answer", ({ intent }, { context }) => {
    if (!intent?.lookup || intent.orders.length || intent.seconds != null || intent.question) {
      throw new Error("Ask about the replay or request a change in separate messages.");
    }
    return { result: { type: "reply", reply: answerReplay(intent.lookup, context!.moment) } };
  })
  .addNode("propose", ({ intent }) => ({ result: { type: "plan", intent: intent! } }))
  .addNode("clarify", ({ intent }) => {
    throw new Error(intent?.question || "Which player or part of the replay should I look at?");
  })
  .addEdge(START, "read_locally")
  .addConditionalEdges("read_locally", (state) => state.intent ? route(state) : "interpret",
    ["interpret", "answer", "propose", "clarify"])
  .addConditionalEdges("interpret", route, ["answer", "propose", "clarify"])
  .addEdge("answer", END)
  .addEdge("propose", END)
  .addEdge("clarify", END)
  .compile();

// Replay context and tool output stay in the browser. Only the interpret node
// makes a request, and its payload is just the current sentence.
export async function dispatch(text: string, moment: Moment): Promise<Response> {
  const { result } = await workflow.invoke({ text }, { context: { moment } });
  return result;
}
