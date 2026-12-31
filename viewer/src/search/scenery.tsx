/** The map itself, and what stands on it. */
import { memo } from "react";
import type { Building, Clip, Team } from "../api";
import { icon } from "../map/art";
import { ART } from "../map/paint";
import { mirrorSpot } from "../map/terrain";
import { clock, hudAt, isDown, type Spot } from "../playback";
import { ROLES } from "../scene";
import { RENDER, useArt } from "./art";
import { roleIcon } from "./bits";
import { foe, px, type Box } from "./play";

export const HUE: Record<Team, string> = { us: "#2fc4f0", them: "#ff5458" };

// The middle of each building on the map picture, in game units, so the icons sit where the buildings stood.
// Towers go lane by lane (top, mid, bot) from the outside in, then the two at the nexus.
const LANES = ["top", "mid", "bot"];
const TOWERS = [...LANES.flatMap((lane) => ["outer", "inner", "base"].map((tier) => `tower-${lane}-${tier}`)), "tower-nexus-top", "tower-nexus-bot"];
const NAMES = [...TOWERS, ...LANES.map((lane) => `inhibitor-${lane}`), "nexus"];
const STOOD: Record<string, [number, number][]> = {
  blue: [[981, 10441], [1512, 6699], [1169, 4287], [5846, 6396], [5048, 4812], [3651, 3696], [10504, 1029], [6919, 1483], [4281, 1253], [1748, 2270], [2177, 1807], [1177, 3588], [3202, 3225], [3476, 1243], [1550, 1665]],
  red: [[4321, 13878], [7951, 13386], [10482, 13654], [8961, 8518], [9769, 10111], [11131, 11214], [13866, 4505], [13328, 8233], [13625, 10577], [12611, 13092], [13054, 12620], [11257, 13663], [11600, 11656], [13616, 11302], [13240, 13237]],
};
const share = (units: number): number => (units + 250) / 15350;
const SPOTS = new Map(Object.entries(STOOD).flatMap(([side, all]) => all.map(([x, y], i): [string, Spot] => [`${side}-${NAMES[i]}`, { u: share(x), v: share(y) }])));
const SIZE: Record<Building["kind"], number> = { tower: 38, inhibitor: 36, nexus: 54 };
const PITS = { dragon: { u: 0.659, v: 0.304 }, baron: { u: 0.342, v: 0.698 } };

/** Shapes the whole page shares, so each picture is loaded and decoded once. */
export const Shapes = memo(function Shapes() {
  const art = useArt();
  const lane = (...spots: [number, number][]) => (
    <polyline points={spots.map(([u, v]) => px({ u, v }).join()).join(" ")} fill="none" stroke="#33463c" strokeWidth="44" strokeLinejoin="round" strokeLinecap="round" />
  );
  const map = (id: string, file: string) => (
    <symbol id={id} viewBox="0 0 1000 1000">
      {art.map === "render" ? <image href={file} width="1000" height="1000" /> : art.map === "riot" ? (
        <image href="/art/map.png" x={ART.left * 1000} y={(1 - ART.top) * 1000} width={(ART.right - ART.left) * 1000} height={(ART.top - ART.bottom) * 1000} preserveAspectRatio="none" />
      ) : (
        <>
          <rect width="1000" height="1000" fill="#1d2a24" /><path d="M100 100L900 900" stroke="#24475a" strokeWidth="80" />
          {lane([0.1, 0.1], [0.9, 0.9])}{lane([0.1, 0.1], [0.08, 0.92], [0.9, 0.92])}{lane([0.1, 0.1], [0.92, 0.08], [0.9, 0.9])}
        </>
      )}
    </symbol>
  );
  const shape = (id: string, file: string, instead: React.ReactNode) => (
    <symbol key={id} id={id} viewBox="0 0 34 34">{art.icons ? <image href={file} width="34" height="34" /> : instead}</symbol>
  );
  const letters = (text: string, size: number) => <text x="17" y="17" fontSize={size} fill="#f0e6d2" textAnchor="middle" dominantBaseline="central">{text}</text>;
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden>
      <defs>
        <clipPath id="round" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".4386" /></clipPath>
        {map("map", "/art/rift_small.webp")}{map("bigmap", RENDER)}
        {ROLES.map((role) => shape(`role-${role}`, roleIcon(role), letters(role[0].toUpperCase(), 26)))}
        <symbol id="role-any" viewBox="0 0 34 34"><circle cx="17" cy="11" r="6.2" fill="#f0e6d2" /><path d="M5.5 29a11.5 10.5 0 0 1 23 0z" fill="#f0e6d2" /></symbol>
        {["dragon", "grubs", "herald", "baron"].map((n) => shape(`pit-${n}`, icon(`pit-${n}`), <><circle cx="17" cy="17" r="16" fill="#24475a" />{letters(n[0].toUpperCase() + n.slice(1), 9)}</>))}
        {(["us", "them"] as const).flatMap((team, i) => (["tower", "inhibitor", "nexus"] as const).map((kind) => (
          shape(`${kind}-${team}`, icon(kind === "tower" ? `tower-${i + 1}00` : `${kind}_building_${["blue", "red"][i]}`), <circle cx="17" cy="17" r="9" fill="#1d2a24" stroke={HUE[team]} strokeWidth="4" />)
        )))}
      </defs>
    </svg>
  );
});

/** The map picture. A reflected one lines its walls up with a play turned to match the drawing. */
export const Ground = ({ big = false, reflected = false, shade }: { big?: boolean; reflected?: boolean; shade: number }) => (
  <>
    <use href={big ? "#bigmap" : "#map"} width="1000" height="1000" transform={reflected ? "matrix(0 1 1 0 0 0)" : undefined} />
    <rect width="1000" height="1000" fill="#010a13" opacity={shade} />
  </>
);

const Put = ({ id, at, size, opacity }: { id: string; at: Spot; size: number; opacity?: number }) => {
  const [x, y] = px(at);
  return <use href={`#${id}`} x={x - size / 2} y={y - size / 2} width={size} height={size} opacity={opacity} />;
};

export type Pit = { kind: "dragon" | "grubs" | "herald" | "baron"; left: number };

/** What a pit holds, and how long until it is there. Null if this patch's timers aren't known. */
export function pitAt(clip: Clip, pit: keyof typeof PITS, t: number): Pit | null {
  const of = (...kinds: string[]) => clip.countdowns.filter((c) => kinds.includes(c.kind));
  const next = (all: Clip["countdowns"]): number => Math.max(0, ...all.filter((c) => c.start <= t && t < c.spawns).map((c) => c.spawns - t));
  if (pit === "dragon") return of("dragon", "elder").length ? { kind: "dragon", left: next(of("dragon", "elder")) } : null;
  const [first, herald, baron] = ["grub", "herald", "baron"].map((kind) => of(kind));
  const hud = hudAt(clip.hud, t);
  const came = (all: Clip["countdowns"]) => all.some((c) => c.spawns <= t);
  const taken = (count: "grubs" | "heralds") => hud.us[count] + hud.them[count];
  if (first.length && !came(herald) && !(came(first) && taken("grubs") >= 3)) return { kind: "grubs", left: next(first) };
  if (herald.length && !came(baron) && !(came(herald) && taken("heralds") >= 1)) return { kind: "herald", left: next(herald) };
  return baron.length ? { kind: "baron", left: next(baron) } : null;
}

type Standing = { clip: Clip | null; buildings: Building[]; t: number; turned?: boolean; timers?: boolean; box?: Box };

/** Every building still standing, and the two pits. Nothing changes between seconds, so t is a whole one. */
export const Standing = memo(function Standing({ clip, buildings, t, turned = false, timers = false, box = [0, 0, 1000] }: Standing) {
  const reflect = clip?.view === 1 && !turned;
  const at = (spot: Spot) => (reflect ? mirrorSpot(spot) : spot);
  const near = (spot: Spot) => {
    const [x, y] = px(spot);
    return x > box[0] - 30 && x < box[0] + box[2] + 30 && y > box[1] - 30 && y < box[1] + box[2] + 30;
  };
  return (
    <g>
      {(clip?.buildings ?? buildings).map((b) => {
        const spot = at(SPOTS.get(b.id) ?? b);
        return near(spot) && !isDown(b.down, t) && <Put key={b.id} id={`${b.kind}-${turned ? foe(b.team) : b.team}`} at={spot} size={SIZE[b.kind]} />;
      })}
      {(["dragon", "baron"] as const).map((name) => {
        const pit = clip ? pitAt(clip, name, t) : { kind: name, left: 0 };
        const spot = at(PITS[name]);
        if (!pit || !near(spot)) return null;
        const [x, y] = px(spot);
        return (
          <g key={name}>
            <Put id={`pit-${pit.kind}`} at={spot} size={58} opacity={pit.left > 0 ? 0.5 : 1} />
            {timers && pit.left > 0 && (
              <>
                <rect x={x - 34} y={y + 24} width="68" height="28" rx="14" fill="#010a13" stroke="#785a28" strokeWidth="1.5" />
                <text className="n" x={x} y={y + 38.5} fontSize="19" fill="#f0e6d2">{clock(Math.ceil(pit.left))}</text>
              </>
            )}
          </g>
        );
      })}
    </g>
  );
});
