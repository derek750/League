/** Draws a Picture onto a canvas. Positions are shares of the map, with (0, 0) at our base, bottom-left. */
import type { Mark, Role, Team } from "../api";
import { clock, TIMER_NAME, type Spot } from "../playback";
import { picture, portrait } from "./art";
import type { Body, Picture } from "./picture";

export const COLOURS: Record<Team, string> = { us: "#4aa8ff", them: "#ff5f56" };
const DARK: Record<Team, string> = { us: "#123a5e", them: "#5e1d1b" };
const LETTER: Record<Role, string> = { top: "T", jungle: "J", mid: "M", bot: "B", support: "S" };
const INK = "#ffe08a";
const FONT = "600 11px system-ui, sans-serif";

/** Radius of a player's marker. Smaller on a small map, but the same however far it is zoomed. */
export const bodySize = (size: number): number => Math.min(16, Math.max(9, size * 0.024));

// Shares of the map: (map units + 250) / 15350.
const PITS: Record<"dragon" | "baron", Spot> = { dragon: { u: 0.659, v: 0.304 }, baron: { u: 0.343, v: 0.699 } };
const PIT_OF: Record<string, keyof typeof PITS> = { dragon: "dragon", elder: "dragon", baron: "baron", herald: "baron", grub: "baron" };
// Riot's map picture covers slightly less than our square frame.
const ART = { left: (-120 + 250) / 15350, right: (14870 + 250) / 15350, bottom: (-120 + 250) / 15350, top: (14980 + 250) / 15350 };

export type Camera = { zoom: number; x: number; y: number };
export type Projection = { toScreen: (s: Spot) => [number, number]; toMap: (x: number, y: number) => Spot; scale: number };

export function projection(size: number, camera: Camera): Projection {
  const scale = size * camera.zoom;
  return {
    scale,
    toScreen: ({ u, v }) => [u * scale + camera.x, (1 - v) * scale + camera.y],
    toMap: (x, y) => ({ u: (x - camera.x) / scale, v: 1 - (y - camera.y) / scale }),
  };
}

type Pen = { c: CanvasRenderingContext2D; at: Projection["toScreen"]; scale: number; r: number };

export function paint(c: CanvasRenderingContext2D, size: number, camera: Camera, shown: Picture, art: boolean, redraw: () => void): void {
  const { toScreen: at, scale } = projection(size, camera);
  const pen: Pen = { c, at, scale, r: bodySize(size) };
  c.clearRect(0, 0, size, size);
  c.lineJoin = c.lineCap = "round";
  c.textAlign = "center";
  c.textBaseline = "middle";
  ground(pen, art ? picture("/art/map.png", redraw) : null);
  if (shown.grid) grid(pen);
  for (const b of shown.buildings) building(pen, b);
  timers(pen, shown);
  for (const w of shown.waves) wave(pen, w);
  for (const r of shown.routes) route(pen, r.points, COLOURS[r.team]);
  for (const w of shown.wards) ward(pen, w);
  for (const b of shown.bodies) trail(pen, b);
  for (const b of shown.bodies) if (b.seen.kind === "lost") lastSeen(pen, b);
  for (const b of shown.bodies) if (b.seen.kind === "here") body(pen, b, b.seen.spot, b.seen.observed, shown.names, art, redraw);
  for (const m of shown.marks) mark(pen, m);
  if (shown.noData) pill(pen, "No data", size / 2, 20); // fixed to the top of the view, however it is zoomed
}

function line({ c, at }: Pen, points: Spot[]): void {
  c.beginPath();
  points.forEach((p, i) => (i ? c.lineTo(...at(p)) : c.moveTo(...at(p))));
}

function ground(pen: Pen, image: HTMLImageElement | null): void {
  const { c, at, scale } = pen;
  const [left, top] = at({ u: 0, v: 1 });
  c.fillStyle = "#14201d";
  c.fillRect(left, top, scale, scale);
  if (image) {
    const [x, y] = at({ u: ART.left, v: ART.top });
    c.globalAlpha = 0.75;
    c.drawImage(image, x, y, (ART.right - ART.left) * scale, (ART.top - ART.bottom) * scale);
    c.globalAlpha = 1;
    return;
  }
  // A plain map with no Riot art: river, lanes, bases and pits.
  c.strokeStyle = "#1f4557";
  c.lineWidth = 0.07 * scale;
  line(pen, [{ u: 0.12, v: 0.88 }, { u: 0.88, v: 0.12 }]);
  c.stroke();
  c.strokeStyle = "#2d3f36";
  c.lineWidth = 0.042 * scale;
  for (const lane of [
    [{ u: 0.1, v: 0.1 }, { u: 0.9, v: 0.9 }],
    [{ u: 0.1, v: 0.1 }, { u: 0.09, v: 0.85 }, { u: 0.15, v: 0.91 }, { u: 0.9, v: 0.9 }],
    [{ u: 0.1, v: 0.1 }, { u: 0.85, v: 0.09 }, { u: 0.91, v: 0.15 }, { u: 0.9, v: 0.9 }],
  ]) {
    line(pen, lane);
    c.stroke();
  }
  for (const [corner, colour] of [[{ u: 0, v: 0 }, "#1b3448"], [{ u: 1, v: 1 }, "#452726"]] as const) {
    const [x, y] = at(corner);
    c.save();
    c.beginPath();
    c.rect(left, top, scale, scale);
    c.clip();
    c.beginPath();
    c.arc(x, y, 0.27 * scale, 0, 2 * Math.PI);
    c.fillStyle = colour;
    c.fill();
    c.restore();
  }
  for (const pit of Object.values(PITS)) {
    c.beginPath();
    c.arc(...at(pit), 0.04 * scale, 0, 2 * Math.PI);
    c.fillStyle = "#1f4557";
    c.fill();
    c.strokeStyle = "#3d7590";
    c.lineWidth = 2;
    c.stroke();
  }
}

function grid(pen: Pen): void {
  const { c } = pen;
  c.strokeStyle = "rgba(255,255,255,.09)";
  c.lineWidth = 1;
  for (let i = 1; i < 10; i++) {
    line(pen, [{ u: i / 10, v: 0 }, { u: i / 10, v: 1 }]);
    c.stroke();
    line(pen, [{ u: 0, v: i / 10 }, { u: 1, v: i / 10 }]);
    c.stroke();
  }
}

function polygon(c: CanvasRenderingContext2D, x: number, y: number, r: number, points: number[][]): void {
  c.beginPath();
  points.forEach(([dx, dy], i) => (i ? c.lineTo(x + dx * r, y + dy * r) : c.moveTo(x + dx * r, y + dy * r)));
  c.closePath();
}

// Outlines in units of the icon's radius: a turret is a crowned shield on a narrow foot, a nexus a notched block.
const TURRET = [[0, -1.35], [0.9, -0.55], [0.55, 0], [0.45, 1.15], [-0.45, 1.15], [-0.55, 0], [-0.9, -0.55]];
const NEXUS = [[-1, -1], [-0.45, -0.7], [0.45, -0.7], [1, -1], [0.7, -0.45], [0.7, 0.45], [1, 1], [0.45, 0.7], [-0.45, 0.7], [-1, 1], [-0.7, 0.45], [-0.7, -0.45]];

function building({ c, at, r: body }: Pen, { kind, team, spot, down }: Picture["buildings"][number]): void {
  const [x, y] = at(spot);
  const r = body * (kind === "nexus" ? 0.85 : kind === "tower" ? 0.6 : 0.55);
  if (kind === "inhibitor") {
    c.beginPath();
    c.arc(x, y, r, 0, 2 * Math.PI);
  } else polygon(c, x, y, r, kind === "tower" ? TURRET : NEXUS);
  c.globalAlpha = down ? 0.35 : 1;
  c.fillStyle = down ? "#2a2a2a" : COLOURS[team];
  c.fill();
  c.strokeStyle = "#0c0c0c";
  c.lineWidth = 1.5;
  c.stroke();
  // The dark heart of the icon. A destroyed building loses it.
  if (!down) {
    polygon(c, x, kind === "tower" ? y - r * 0.45 : y, r * 0.42, [[0, -1], [1, 0], [0, 1], [-1, 0]]);
    c.fillStyle = "#0c0c0c";
    c.fill();
  }
  c.globalAlpha = 1;
}

function label({ c }: Pen, text: string, x: number, y: number, colour = "#e9e4d4"): void {
  c.font = FONT;
  c.lineWidth = 3;
  c.strokeStyle = "rgba(6,12,16,.9)";
  c.strokeText(text, x, y);
  c.fillStyle = colour;
  c.fillText(text, x, y);
}

function pill({ c }: Pick<Pen, "c">, text: string, x: number, y: number): void {
  c.font = FONT;
  const width = c.measureText(text).width + 14;
  c.beginPath();
  c.roundRect(x - width / 2, y - 9, width, 18, 9);
  c.fillStyle = "rgba(20,19,18,.88)";
  c.fill();
  c.fillStyle = "#f2f0ec";
  c.fillText(text, x, y + 0.5);
}

function timers(pen: Pen, shown: Picture): void {
  const rows = { dragon: 0, baron: 0 };
  for (const t of shown.timers) {
    const pit = PIT_OF[t.kind];
    if (!pit || rows[pit] > 0) continue; // only the next one at each pit
    const [x, y] = pen.at(PITS[pit]);
    rows[pit]++;
    pill(pen, `${TIMER_NAME[t.kind]} ${clock(t.left)}`, x, y);
  }
}

function wave({ c, at }: Pen, w: Picture["waves"][number]): void {
  const [x, y] = at(w);
  c.fillStyle = COLOURS[w.team];
  c.globalAlpha = 0.6;
  for (const [dx, dy] of [[-4, -2], [0, 3], [4, -2]]) {
    c.beginPath();
    c.arc(x + dx, y + dy, 2, 0, 2 * Math.PI);
    c.fill();
  }
  c.globalAlpha = 1;
}

function route(pen: Pen, points: Spot[], colour: string): void {
  const { c, at } = pen;
  c.strokeStyle = colour;
  c.globalAlpha = 0.65;
  c.lineWidth = 2.5;
  line(pen, points);
  c.stroke();
  c.beginPath();
  c.arc(...at(points[0]), 4, 0, 2 * Math.PI);
  c.stroke();
  arrowHead(pen, points[points.length - 2], points[points.length - 1]);
  c.globalAlpha = 1;
}

function arrowHead({ c, at }: Pen, from: Spot, to: Spot): void {
  const [[x0, y0], [x, y]] = [at(from), at(to)];
  const angle = Math.atan2(y - y0, x - x0);
  c.beginPath();
  c.moveTo(x - 10 * Math.cos(angle - 0.45), y - 10 * Math.sin(angle - 0.45));
  c.lineTo(x, y);
  c.lineTo(x - 10 * Math.cos(angle + 0.45), y - 10 * Math.sin(angle + 0.45));
  c.stroke();
}

function trail(pen: Pen, { team, trail: lines }: Body): void {
  const { c } = pen;
  c.strokeStyle = COLOURS[team];
  c.lineWidth = 2;
  lines.forEach((l, i) => {
    c.globalAlpha = 0.2 + (0.6 * (i + 1)) / lines.length;
    c.setLineDash(l.observed ? [] : [2, 4]);
    line(pen, [l.from, l.to]);
    c.stroke();
  });
  c.setLineDash([]);
  c.globalAlpha = 1;
}

const initials = (b: Body): string => (b.champion ? b.champion.replace(/[^A-Za-z]/g, "").slice(0, 2) : b.role ? LETTER[b.role] : "?");

function lastSeen(pen: Pen, b: Body): void {
  if (b.seen.kind !== "lost" || !b.seen.lastSeen) return;
  const { c, at, r } = pen;
  const [x, y] = at(b.seen.lastSeen);
  c.globalAlpha = Math.max(0.2, 0.55 - b.seen.lastSeen.ago / 120); // fainter the older it is
  c.setLineDash([3, 3]);
  c.beginPath();
  c.arc(x, y, r - 2, 0, 2 * Math.PI);
  c.strokeStyle = COLOURS[b.team];
  c.lineWidth = 1.5;
  c.stroke();
  c.setLineDash([]);
  label(pen, initials(b), x, y);
  c.globalAlpha = 1;
}

function body(pen: Pen, b: Body, spot: Spot, observed: boolean, names: boolean, art: boolean, redraw: () => void): void {
  const { c, at, r } = pen;
  const [x, y] = at(spot);
  const face = art && b.champion ? picture(portrait(b.champion), redraw) : null;
  c.beginPath();
  c.arc(x, y, r, 0, 2 * Math.PI);
  c.fillStyle = DARK[b.team];
  c.fill();
  if (face) {
    c.save();
    c.clip();
    c.drawImage(face, x - r, y - r, 2 * r, 2 * r);
    c.restore();
  } else {
    c.font = `700 ${Math.round(r * 0.8)}px system-ui, sans-serif`;
    c.fillStyle = "#fff";
    c.fillText(initials(b), x, y + 0.5);
  }
  c.beginPath();
  c.arc(x, y, r, 0, 2 * Math.PI);
  c.strokeStyle = COLOURS[b.team];
  c.lineWidth = 2.5;
  c.setLineDash(observed ? [] : [4, 3]);
  c.stroke();
  c.setLineDash([]);
  if (b.casting) {
    c.beginPath();
    c.arc(x, y, r + 5, 0, 2 * Math.PI);
    c.strokeStyle = INK;
    c.lineWidth = 2;
    c.stroke();
  }
  if (names && (b.name || b.champion)) label(pen, b.name || b.champion, x, y + r + 8);
}

function ward({ c, at }: Pen, w: Picture["wards"][number]): void {
  const [x, y] = at(w);
  c.beginPath();
  c.arc(x, y, 6, 0, 2 * Math.PI);
  c.fillStyle = w.kind === "control" ? "#e26bd0" : "#e9d86b";
  c.fill();
  c.lineWidth = 2;
  c.strokeStyle = COLOURS[w.team];
  c.stroke();
}

function mark(pen: Pen, m: Mark): void {
  const { c, at } = pen;
  const points = m.points.map(([u, v]) => ({ u, v }));
  const last = points[points.length - 1];
  c.strokeStyle = INK;
  c.lineWidth = 3;
  if (m.kind === "text") {
    c.font = "700 15px system-ui, sans-serif";
    c.lineWidth = 4;
    c.strokeStyle = "rgba(6,12,16,.9)";
    c.strokeText(m.text, ...at(points[0]));
    c.fillStyle = INK;
    c.fillText(m.text, ...at(points[0]));
  } else if (m.kind === "circle") {
    const [[x, y], [x1, y1]] = [at(points[0]), at(last)];
    c.beginPath();
    c.arc(x, y, Math.hypot(x1 - x, y1 - y), 0, 2 * Math.PI);
    c.stroke();
  } else {
    line(pen, points);
    c.stroke();
    if (m.kind === "arrow" && points.length > 1) arrowHead(pen, points[0], last);
  }
}
