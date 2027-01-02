/** Draws a Picture onto a canvas. Positions are shares of the map, with (0, 0) at our base, bottom-left. */
import type { Mark, Role, Team } from "../api";
import { clock, TIMER_NAME, type Spot } from "../playback";
import { campCountdown, campVisible, type CampState } from "../camps";
import { drake, icon, picture, portrait } from "./art";
import { MAP_SHADE, PIT_SPOTS, STRUCTURE_SIZE, TEAM_COLOURS, structureIcon } from "./appearance";
import type { Body, Picture } from "./picture";
import { mirrorSpot } from "./terrain";
import { sees, sight, type Walls } from "./vision";

export const COLOURS: Record<Team, string> = { us: "#4aa8ff", them: "#ff5f56" };
const DARK: Record<Team, string> = { us: "#123a5e", them: "#5e1d1b" };
const LETTER: Record<Role, string> = { top: "T", jungle: "J", mid: "M", bot: "B", support: "S" };
const INK = "#ffe08a";
const FACE = '"Geist Variable", system-ui, sans-serif';
const FONT = `600 11px ${FACE}`;

/** Radius of a player's marker. Smaller on a small map, but the same however far it is zoomed. */
export const bodySize = (size: number): number => Math.min(16, Math.max(9, size * 0.024));

// Shares of the map: (map units + 250) / 15350.
// The middle of each pool on the map picture.
const PITS: Record<"dragon" | "baron", Spot> = { dragon: { u: 0.663, v: 0.299 }, baron: { u: 0.332, v: 0.703 } };
// Riot's map picture covers slightly less than our square frame.
export const ART = { left: (-120 + 250) / 15350, right: (14870 + 250) / 15350, bottom: (-120 + 250) / 15350, top: (14980 + 250) / 15350 };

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

type Pen = { c: CanvasRenderingContext2D; at: Projection["toScreen"]; scale: number; r: number; search: boolean; art: boolean; redraw: () => void };

export function paint(c: CanvasRenderingContext2D, size: number, camera: Camera, shown: Picture, art: boolean, redraw: () => void, detailedMap = false, searchStyle = false): void {
  const { toScreen: at, scale } = projection(size, camera);
  const pen: Pen = { c, at, scale, r: searchStyle ? size * .023 : bodySize(size), search: searchStyle, art, redraw };
  c.clearRect(0, 0, size, size);
  c.lineJoin = c.lineCap = "round";
  c.textAlign = "center";
  c.textBaseline = "middle";
  const image = art ? picture("/art/map.png", redraw) : null;
  const detailed = art && detailedMap ? picture("/art/rift.webp", redraw) : null;
  c.save();
  if (shown.mirrored) {
    // Reflecting across the river line swaps the map's own x and y.
    const [x, y] = at({ u: 0, v: 1 });
    c.transform(0, 1, 1, 0, x - y, y - x);
  }
  if (detailed) {
    // The detailed render already covers the whole map frame. Keep the minimap
    // image for the existing wall mask so vision does not depend on the artwork.
    c.drawImage(detailed, ...at({ u: 0, v: 1 }), scale, scale);
  } else ground(pen, image);
  if (searchStyle) {
    c.fillStyle = `rgba(1,10,19,${MAP_SHADE})`;
    c.fillRect(...at({ u: 0, v: 1 }), scale, scale);
  }
  c.restore();
  const walls = wallsOf(image, shown.mirrored);
  if (shown.vision) fog(pen, shown, walls);
  if (shown.grid) grid(pen);
  for (const b of shown.buildings) building(pen, b);
  objectives(pen, shown, art, redraw);
  for (const camp of shown.camps) campMark(pen, camp);
  for (const w of shown.waves) wave(pen, w);
  for (const r of shown.routes) route(pen, r.points, COLOURS[r.team]);
  for (const w of shown.wards) ward(pen, w);
  for (const b of shown.bodies) trail(pen, b);
  for (const b of shown.bodies) if (b.seen.kind === "lost") lastSeen(pen, b);
  const unseen = new Set<string>();
  for (const b of shown.bodies) {
    if (b.seen.kind !== "here") continue;
    // Faded rather than hidden: with no wards recorded, the team may well have seen them.
    if (shown.vision && b.team !== shown.vision.team && !sees(shown.vision.sources, b.seen.spot, walls)) unseen.add(b.id);
    c.globalAlpha = unseen.has(b.id) ? 0.35 : 1;
    body(pen, b, b.seen.spot, b.seen.observed, art, redraw);
    c.globalAlpha = 1;
  }
  if (shown.names) names(pen, shown.bodies, unseen);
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
  c.fillStyle = image ? "#050506" : "#14201d";
  c.fillRect(left, top, scale, scale);
  if (image) {
    const [x, y] = at({ u: ART.left, v: ART.top });
    c.imageSmoothingQuality = "high";
    c.drawImage(sharpened(image), x, y, (ART.right - ART.left) * scale, (ART.top - ART.bottom) * scale);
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

const SHARP_PX = 2048;
const sharp = new WeakMap<HTMLImageElement, HTMLCanvasElement>();

/** Riot's map picture is small. This enlarges it once and redraws its blurred wall edges as clean ones. */
function sharpened(image: HTMLImageElement): HTMLCanvasElement {
  const made = sharp.get(image);
  if (made) return made;
  const copy = document.createElement("canvas");
  copy.width = copy.height = SHARP_PX;
  const c = copy.getContext("2d", { willReadFrequently: true })!;
  c.imageSmoothingQuality = "high";
  c.drawImage(image, 0, 0, SHARP_PX, SHARP_PX);
  const all = c.getImageData(0, 0, SHARP_PX, SHARP_PX);
  const px = all.data;
  for (let i = 0; i < px.length; i += 4) {
    const light = px[i] + px[i + 1] + px[i + 2];
    if (light >= 290) continue; // open ground is never darker than this
    const open = Math.max(0, Math.min(1, (light - 130) / 70));
    const gain = light ? (open * 290) / light : 0;
    for (let k = 0; k < 3; k++) px[i + k] = px[i + k] * gain + (1 - open) * 5;
  }
  c.putImageData(all, 0, 0);
  sharp.set(image, copy);
  return copy;
}

const WALL_PX = 512;
const masks = new WeakMap<HTMLImageElement, Uint8ClampedArray>();

/** Walls are the black parts of Riot's map picture. Without the picture there are none to block sight. */
function wallsOf(image: HTMLImageElement | null, mirrored: boolean): Walls {
  if (!image) return () => false;
  let pixels = masks.get(image);
  if (!pixels) {
    const copy = document.createElement("canvas");
    copy.width = copy.height = WALL_PX;
    const c = copy.getContext("2d", { willReadFrequently: true })!;
    c.drawImage(image, 0, 0, WALL_PX, WALL_PX);
    pixels = c.getImageData(0, 0, WALL_PX, WALL_PX).data;
    masks.set(image, pixels);
  }
  return (spot) => {
    const { u, v } = mirrored ? mirrorSpot(spot) : spot;
    const x = Math.floor(((u - ART.left) / (ART.right - ART.left)) * WALL_PX);
    const y = Math.floor(((ART.top - v) / (ART.top - ART.bottom)) * WALL_PX);
    if (x < 0 || y < 0 || x >= WALL_PX || y >= WALL_PX) return true;
    const i = 4 * (y * WALL_PX + x);
    return pixels[i] + pixels[i + 1] + pixels[i + 2] < 60;
  };
}

// The fog is built apart from the map, so that cutting sight out of it leaves the map underneath.
// It is small on purpose: enlarging it is what makes its edges soft.
const FOG_PX = 288;
let layer: HTMLCanvasElement | null = null;

function fog({ c, at, scale }: Pen, shown: Picture, walls: Walls): void {
  if (!layer) {
    layer = document.createElement("canvas");
    layer.width = layer.height = FOG_PX;
  }
  const f = layer.getContext("2d")!;
  f.globalCompositeOperation = "copy";
  f.fillStyle = "rgba(3,4,8,.6)";
  f.fillRect(0, 0, FOG_PX, FOG_PX);
  f.globalCompositeOperation = "destination-out";
  f.fillStyle = "#000";
  for (const source of shown.vision!.sources) {
    f.beginPath();
    for (const { u, v } of sight(source, walls)) f.lineTo(u * FOG_PX, (1 - v) * FOG_PX);
    f.fill();
  }
  const [left, top] = at({ u: 0, v: 1 });
  c.drawImage(layer, left, top, scale, scale);
}

const CAMP_COLOUR: Partial<Record<CampState["kind"], string>> = { blue: "#6fb4ff", red: "#ff8a6b", scuttle: "#8fe0c0" };

/** A countdown in a dark pill. Approximate times are marked with a tilde and yellow text. */
function campMark(pen: Pen, camp: CampState): void {
  if (!campVisible(camp)) return;
  const { c, at, r } = pen;
  const [x, y] = at(camp.spot);
  const countdown = campCountdown(camp);
  if (countdown !== null) return pill(pen, (camp.estimated ? "~" : "") + clock(countdown), x, y, camp.estimated ? INK : undefined);
  c.beginPath();
  c.arc(x, y, r * 0.24, 0, 2 * Math.PI);
  c.fillStyle = camp.left != null ? "#59616b" : CAMP_COLOUR[camp.kind] ?? "#e3d7a8";
  c.fill();
  c.strokeStyle = "rgba(8,8,9,.85)";
  c.lineWidth = 2;
  c.stroke();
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

// Outlines in units of the icon's radius: a turret is a gem over a tapered foot, a nexus a notched block.
const GEM = [[0, -1.5], [0.8, -0.65], [0, 0.2], [-0.8, -0.65]];
const FOOT = [[-0.8, -0.4], [0, 0.42], [0.8, -0.4], [0.5, 1.3], [-0.5, 1.3]];
const NEXUS = [[-1, -1], [-0.45, -0.7], [0.45, -0.7], [1, -1], [0.7, -0.45], [0.7, 0.45], [1, 1], [0.45, 0.7], [-0.45, 0.7], [-1, 1], [-0.7, 0.45], [-0.7, -0.45]];
const DIAMOND = [[0, -1], [1, 0], [0, 1], [-1, 0]];
// Lit from above: the top of an icon, its middle and its shaded foot.
const METAL: Record<Team | "down", [string, string, string]> = {
  us: ["#8cc4ff", "#4a8fe0", "#275a9e"], them: ["#ff9a8f", "#dd4d45", "#8e2522"], down: ["#5a5a5a", "#444", "#333"],
};
const RIM = "#08090b";

function building(pen: Pen, { kind, team, spot, down }: Picture["buildings"][number]): void {
  const { c, at, r: body } = pen;
  const [x, y] = at(spot);
  if (pen.search) {
    if (down) return;
    const image = pen.art ? picture(icon(structureIcon(kind, team)), pen.redraw) : null;
    if (image) {
      const size = STRUCTURE_SIZE[kind] * pen.scale / 1000;
      c.drawImage(image, x - size / 2, y - size / 2, size, size);
      return;
    }
  }
  const r = body * (kind === "nexus" ? 0.75 : kind === "tower" ? 0.52 : 0.55);
  const [high, middle, low] = METAL[down ? "down" : team];
  const shade = c.createLinearGradient(0, y - 1.4 * r, 0, y + 1.3 * r);
  shade.addColorStop(0, high);
  shade.addColorStop(0.5, middle);
  shade.addColorStop(1, low);
  const rim = Math.max(1.5, r * 0.26);
  const part = (outline: () => void, fill: string | CanvasGradient) => {
    outline();
    c.strokeStyle = RIM;
    c.lineWidth = rim;
    c.stroke();
    c.fillStyle = fill;
    c.fill();
  };
  c.globalAlpha = down ? 0.45 : 1;
  if (kind === "tower") {
    part(() => polygon(c, x, y, r, FOOT), shade);
    part(() => polygon(c, x, y, r, GEM), shade);
    polygon(c, x, y - 0.65 * r, r * 0.34, DIAMOND);
    c.fillStyle = RIM;
    c.fill();
  } else if (kind === "inhibitor") {
    const ring = (size: number) => () => {
      c.beginPath();
      c.arc(x, y, size, 0, 2 * Math.PI);
    };
    part(ring(r), shade);
    ring(r * 0.68)();
    c.fillStyle = RIM;
    c.fill();
    polygon(c, x, y, r * 0.44, DIAMOND);
    c.fillStyle = shade;
    c.fill();
  } else {
    part(() => polygon(c, x, y, r, NEXUS), shade);
    polygon(c, x, y, r * 0.44, DIAMOND);
    c.fillStyle = RIM;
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

function pill({ c }: Pick<Pen, "c">, text: string, x: number, y: number, colour = "#f2f0ec"): void {
  c.font = FONT;
  const width = c.measureText(text).width + 12;
  c.beginPath();
  c.roundRect(x - width / 2, y - 8.5, width, 17, 8.5);
  c.fillStyle = "rgba(14,14,15,.86)";
  c.fill();
  c.fillStyle = colour;
  c.fillText(text, x, y + 0.5);
}

function objectives(pen: Pen, shown: Picture, art: boolean, redraw: () => void): void {
  const { c } = pen;
  if (pen.search) {
    const k = pen.scale / 1000;
    for (const marker of shown.objectives) {
      const spot = PIT_SPOTS[marker.pit];
      const [x, y] = pen.at(shown.mirrored ? mirrorSpot(spot) : spot);
      const kind = marker.kind === "grub" ? "grubs" : marker.kind;
      const image = art ? picture(kind === "elder" ? drake("elder") : icon(`pit-${kind}`), redraw) : null;
      c.save();
      c.globalAlpha = marker.left != null ? .5 : 1;
      if (image) c.drawImage(image, x - 29 * k, y - 29 * k, 58 * k, 58 * k);
      else label(pen, TIMER_NAME[marker.kind], x, y);
      c.restore();
      if (marker.left == null) continue;
      c.beginPath();
      c.roundRect(x - 34 * k, y + 24 * k, 68 * k, 28 * k, 14 * k);
      c.fillStyle = "#010a13";
      c.fill();
      c.strokeStyle = "#785a28";
      c.lineWidth = 1.5 * k;
      c.stroke();
      c.font = `${19 * k}px system-ui, sans-serif`;
      c.fillStyle = "#f0e6d2";
      c.fillText(clock(marker.left), x, y + 38.5 * k);
    }
    return;
  }
  for (const marker of shown.objectives) {
    const spot = PITS[marker.pit];
    const [x, y] = pen.at(shown.mirrored ? mirrorSpot(spot) : spot);
    const name = TIMER_NAME[marker.kind];
    if (marker.left != null) {
      label(pen, name, x, y - 9);
      pill(pen, clock(marker.left), x, y + 8);
      continue;
    }
    const r = Math.max(10, pen.r * 0.95);
    const image = art ? picture(marker.kind === "elder" ? drake("elder") : icon(marker.kind + "-100"), redraw) : null;
    c.save();
    c.beginPath();
    c.arc(x, y, r + 2, 0, Math.PI * 2);
    c.fillStyle = "rgba(14,14,15,.86)";
    c.fill();
    const colour = marker.pit === "dragon" ? "#b9e6ea" : "#e4abff";
    c.strokeStyle = colour;
    c.lineWidth = 1.3;
    c.stroke();
    if (image) {
      c.drawImage(image, x - r, y - r, r * 2, r * 2);
    } else {
      c.fillStyle = colour;
      c.font = "bold 13px system-ui";
      c.fillText(name[0], x, y);
    }
    c.restore();
    label(pen, name, x, y + r + 11);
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

// Round caps turn short dashes into dots. Keep the spacing across adjacent samples.
const DOTS = [0.1, 5];

function route(pen: Pen, points: Spot[], colour: string): void {
  const { c } = pen;
  c.save();
  c.strokeStyle = colour;
  c.globalAlpha = 0.65;
  c.lineWidth = 2.5;
  c.setLineDash(DOTS);
  line(pen, points);
  c.stroke();
  c.restore();
}

function trail(pen: Pen, { team, trail }: Body): void {
  const { c, at } = pen;
  if (!trail.length) return;
  if (pen.search) {
    c.save();
    const width = 7 * pen.scale / 1000;
    for (const [i, segment] of trail.entries()) {
      const blend = (s: number): Spot => ({ u: segment.from.u + (segment.to.u - segment.from.u) * s, v: segment.from.v + (segment.to.v - segment.from.v) * s });
      c.globalAlpha = ((i + 1) / trail.length) ** 1.25;
      const points = segment.observed ? [segment.from, segment.to] : [blend(.22), blend(.62)];
      line(pen, points);
      c.strokeStyle = "#010a13";
      c.lineWidth = width * 1.8;
      c.stroke();
      c.strokeStyle = TEAM_COLOURS[team];
      c.lineWidth = width;
      c.stroke();
      if (i % 5 === 0) {
        c.beginPath();
        c.arc(...at(segment.from), width * .85, 0, Math.PI * 2);
        c.fillStyle = "#010a13";
        c.fill();
        c.lineWidth = width * .42;
        c.stroke();
      }
    }
    c.restore();
    return;
  }
  c.save();
  c.strokeStyle = COLOURS[team];
  c.lineWidth = 2;
  c.setLineDash(DOTS);
  for (const [i, segment] of trail.entries()) {
    const previous = trail[i - 1];
    if (!previous || previous.observed !== segment.observed) {
      if (previous) c.stroke();
      c.beginPath();
      c.globalAlpha = segment.observed ? 0.75 : 0.4;
      c.moveTo(...at(segment.from));
    } else if (previous.to.u !== segment.from.u || previous.to.v !== segment.from.v) {
      c.moveTo(...at(segment.from));
    }
    c.lineTo(...at(segment.to));
  }
  c.stroke();
  c.restore();
}

const initials = (b: Body): string => (b.champion ? b.champion.replace(/[^A-Za-z]/g, "").slice(0, 2) : b.role ? LETTER[b.role] : "?");

function lastSeen(pen: Pen, b: Body): void {
  if (b.seen.kind !== "lost" || !b.seen.lastSeen) return;
  const { c, at, r } = pen;
  const [x, y] = at(b.seen.lastSeen);
  if (pen.search) {
    c.save();
    c.globalAlpha = .5;
    body(pen, b, b.seen.lastSeen, false, pen.art, pen.redraw);
    c.restore();
    return;
  }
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

function body(pen: Pen, b: Body, spot: Spot, observed: boolean, art: boolean, redraw: () => void): void {
  const { c, at, r } = pen;
  const [x, y] = at(spot);
  const face = art && b.champion ? picture(portrait(b.champion), redraw) : null;
  if (pen.search) {
    c.save();
    c.beginPath();
    c.arc(x, y, r * 1.14, 0, 2 * Math.PI);
    c.fillStyle = "#010a13";
    c.fill();
    c.beginPath();
    c.arc(x, y, r * .92, 0, 2 * Math.PI);
    c.fillStyle = DARK[b.team];
    c.fill();
    if (face) {
      c.save();
      c.clip();
      c.drawImage(face, x - r * 1.05, y - r * 1.05, r * 2.1, r * 2.1);
      c.restore();
    } else {
      c.font = `700 ${r * .8}px system-ui, sans-serif`;
      c.fillStyle = "#f0e6d2";
      c.fillText(initials(b), x, y);
    }
    c.beginPath();
    c.arc(x, y, r, 0, 2 * Math.PI);
    c.strokeStyle = TEAM_COLOURS[b.team];
    c.lineWidth = r * .17;
    c.setLineDash(observed ? [] : [r * .3, r * .22]);
    c.stroke();
    c.setLineDash([]);
    if (b.casting) {
      c.beginPath();
      c.arc(x, y, r * 1.32, 0, 2 * Math.PI);
      c.strokeStyle = INK;
      c.lineWidth = 2;
      c.stroke();
    }
    c.restore();
    return;
  }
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
    c.font = `700 ${Math.round(r * 0.8)}px ${FACE}`;
    c.fillStyle = "#fff";
    c.fillText(initials(b), x, y + 0.5);
  }
  c.beginPath();
  c.arc(x, y, r, 0, 2 * Math.PI);
  c.strokeStyle = "rgba(6,7,9,.8)";
  c.lineWidth = 4.5;
  c.stroke();
  c.strokeStyle = COLOURS[b.team];
  c.lineWidth = 2;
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
}

/** Names under the players. One that would run into another is left out, and its portrait still says who it is. */
function names(pen: Pen, bodies: Body[], unseen: Set<string>): void {
  const { c, at, r } = pen;
  const taken: [number, number, number][] = [];
  c.font = FONT;
  for (const b of bodies) {
    const text = b.name || b.champion;
    if (b.seen.kind !== "here" || !text) continue;
    const [x, y0] = at(b.seen.spot);
    const y = y0 + r + 9;
    const half = c.measureText(text).width / 2 + 3;
    if (taken.some(([tx, ty, th]) => Math.abs(tx - x) < th + half && Math.abs(ty - y) < 13)) continue;
    taken.push([x, y, half]);
    c.globalAlpha = unseen.has(b.id) ? 0.4 : 1;
    label(pen, text, x, y);
  }
  c.globalAlpha = 1;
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
  const { c } = pen;
  c.strokeStyle = INK;
  c.lineWidth = 3;
  line(pen, m.points.map(([u, v]) => ({ u, v })));
  c.stroke();
}
