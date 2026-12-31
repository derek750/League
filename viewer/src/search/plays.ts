/** Plays to start from. Drawn by hand, not taken from any game. */
import type { Role, Scene, Team } from "../api";
import { emptyScene, followLine } from "../scene";
import type { Spot } from "../playback";

type Route = [u: number, v: number][];
type Drawn = { name: string; seconds: number } & Partial<Record<Team, Partial<Record<Role, Route>>>>;

const DRAWN: Drawn[] = [
  { name: "Four-man bot dive", seconds: 15,
    us: { jungle: [[0.619,0.369],[0.678,0.373],[0.752,0.307],[0.826,0.307],[0.869,0.264]], mid: [[0.604,0.432],[0.639,0.396],[0.689,0.365],[0.752,0.307],[0.826,0.307],[0.846,0.287],[0.869,0.287],[0.877,0.311]], bot: [[0.779,0.092],[0.9,0.217]], support: [[0.83,0.119],[0.83,0.15],[0.916,0.252]] },
    them: { bot: [[0.924,0.299]] } },
  { name: "Set up around dragon", seconds: 20,
    us: { top: [[0.451,0.451],[0.545,0.373],[0.6,0.373]], jungle: [[0.502,0.271],[0.471,0.307],[0.502,0.338],[0.588,0.381],[0.643,0.381],[0.678,0.346],[0.658,0.311]], mid: [[0.521,0.502],[0.615,0.408],[0.639,0.408]], bot: [[0.6,0.1],[0.615,0.162],[0.693,0.182],[0.65,0.217],[0.619,0.24]], support: [[0.74,0.119],[0.795,0.158],[0.795,0.217],[0.768,0.283],[0.721,0.33]] } },
  { name: "Three-man top dive", seconds: 15,
    us: { top: [[0.1,0.799],[0.115,0.799],[0.24,0.916]], jungle: [[0.205,0.631],[0.236,0.658],[0.236,0.717],[0.213,0.775],[0.213,0.865],[0.244,0.896],[0.271,0.896]], mid: [[0.419,0.643],[0.4,0.736],[0.361,0.775],[0.299,0.811],[0.342,0.861],[0.311,0.9]] },
    them: { top: [[0.311,0.932]] } },
  { name: "Herald to mid", seconds: 30,
    us: { jungle: [[0.342,0.701],[0.318,0.678],[0.318,0.654],[0.447,0.533],[0.537,0.533],[0.568,0.545]], mid: [[0.439,0.451],[0.584,0.568]], support: [[0.307,0.717],[0.314,0.654],[0.447,0.533],[0.529,0.533],[0.557,0.561]] },
    them: { mid: [[0.6,0.6],[0.639,0.639],[0.639,0.65]] } },
  { name: "Baron setup", seconds: 20,
    us: { top: [[0.115,0.701],[0.119,0.646],[0.174,0.674],[0.217,0.65],[0.311,0.65]], jungle: [[0.229,0.549],[0.229,0.639],[0.248,0.658],[0.299,0.658],[0.342,0.689]], mid: [[0.451,0.471],[0.451,0.529],[0.408,0.572],[0.408,0.619]], support: [[0.393,0.545],[0.393,0.584],[0.361,0.615],[0.361,0.635]] } },
  { name: "Mid gank from both sides", seconds: 12,
    us: { jungle: [[0.299,0.619],[0.459,0.619],[0.533,0.561]], mid: [[0.439,0.439],[0.529,0.533]], support: [[0.682,0.361],[0.564,0.471],[0.564,0.514]] },
    them: { mid: [[0.549,0.561],[0.564,0.561],[0.584,0.58]] } },
];

/** Rounds the corners of a route, keeping its ends. */
function rounded(line: Spot[], times = 3): Spot[] {
  if (!times || line.length < 3) return line;
  const mix = (a: Spot, b: Spot, share: number): Spot => ({ u: a.u + share * (b.u - a.u), v: a.v + share * (b.v - a.v) });
  return rounded([line[0], ...line.slice(1).flatMap((b, i) => [mix(line[i], b, 0.25), mix(line[i], b, 0.75)]), line[line.length - 1]], times - 1);
}

function sceneFrom({ name, seconds, ...sides }: Drawn): Scene {
  let scene: Scene = { ...emptyScene(), name, seconds };
  for (const team of ["us", "them"] as const) {
    for (const [role, route] of Object.entries(sides[team] ?? {}) as [Role, Route][]) {
      const line = rounded(route.map(([u, v]) => ({ u, v })));
      const id = `${team}-${role}`;
      scene = { ...scene, players: [...scene.players, { id, team, role, champion: "", hidden: false, path: [{ t: 0, ...line[0], gap: false }] }] };
      if (line.length > 1) scene = followLine(scene, id, line, 16);
    }
  }
  return scene;
}

export const PLAYS: Scene[] = DRAWN.map(sceneFrom);
