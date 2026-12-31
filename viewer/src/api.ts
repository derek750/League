import type { components } from "./api-types";

type Schemas = components["schemas"];
export type Clip = Schemas["Clip"];
export type Track = Schemas["Track"];
export type ClipEvent = Schemas["ClipEvent"];
export type HudState = Schemas["HudState"];
export type TeamState = Schemas["TeamState"];
export type Building = Schemas["Building"];
export type MinionRules = Schemas["MinionRules"];
export type GameSummary = Schemas["GameSummary"];
export type Moment = Schemas["Moment"];
export type ContextMatch = Schemas["ContextMatch"];
export type ContextAnswer = Schemas["SearchFromHereAnswer"];
export type ContextRequest = Schemas["SearchFromHereRequest"];
export type Answer = Schemas["Answer"];
export type Health = Schemas["Health"];
export type SceneSummary = Schemas["SceneSummary"];
export type SavedScene = Schemas["Scene"];
export type Keyframe = Schemas["Keyframe"];
export type Ward = Schemas["Ward"];
export type Team = Clip["players"][number]["team"];
export type Role = Clip["players"][number]["role"];
export type Method = Health["methods"][number];
export type View = Clip["view"];

/** A scene as the editor holds it, with every field the server would otherwise fill in. */
export type ScenePlayer = Required<Schemas["ScenePlayer"]>;
export type Mark = Required<Schemas["Mark"]>;
export type Scene = Required<Omit<Schemas["SceneDraft"], "players" | "marks">> & { players: ScenePlayer[]; marks: Mark[] };

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new Error("The Ghostline server isn't answering. Start it with `uv run ghostline serve`.");
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new Error(typeof problem?.detail === "string" ? problem.detail : `The server refused that (${response.status}).`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export type ReplayQuery = Schemas["ReplayQuery"];
export type ScenarioIntent = Schemas["ScenarioIntent"];

export const api = {
  health: () => call<Health>("/health"),
  map: () => call<Building[]>("/map"),
  games: (text: string) => call<GameSummary[]>(`/games?text=${encodeURIComponent(text)}`),
  game: (id: string, view: View = 0) => call<Clip>(`/games/${encodeURIComponent(id)}/clip?view=${view}`),
  search: (scene: Scene, method: Method, otherGames: boolean) => call<Moment[]>("/search", "POST", { scene, method, other_games: otherGames }),
  interpret: (text: string) => call<Schemas["ScenarioIntent"]>("/analyze/interpret", "POST", { text }),
  fromHere: (request: ContextRequest) => call<ContextAnswer>("/search-from-here", "POST", request),
  ask: (text: string) => call<Answer>("/ask", "POST", { text }),
  scenes: () => call<SceneSummary[]>("/scenes"),
  scene: (id: string) => call<SavedScene>(`/scenes/${id}`),
  saveScene: (scene: Scene, id: string | null) => call<SavedScene>(id ? `/scenes/${id}` : "/scenes", id ? "PUT" : "POST", scene),
  deleteScene: (id: string) => call<void>(`/scenes/${id}`, "DELETE"),
};
