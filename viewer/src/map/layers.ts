/** What can be switched on and off. The choice is remembered on this computer. */
import { useState } from "react";

export const LAYERS = {
  hud: "Scoreboard",
  names: "Names",
  trails: "Trails",
  lastSeen: "Last seen",
  buildings: "Buildings",
  camps: "Jungle camps",
  campTimers: "Jungle timers",
  objectives: "Objective timers",
  feed: "Kill feed",
  marks: "Drawings",
  wards: "Wards",
  sketch: "My scene over results",
  minions: "Minions (simulated)",
  grid: "Grid",
} as const;

export type Layer = keyof typeof LAYERS;
export type Layers = Record<Layer, boolean>;

const KEY = "ghostline.layers";
const DEFAULT: Layers = {
  hud: true, names: true, trails: true, lastSeen: true, buildings: true, camps: true, campTimers: true, objectives: true,
  feed: true, marks: true, wards: true, sketch: true, minions: false, grid: false,
};

export function useLayers(): [Layers, (layer: Layer) => void] {
  const [layers, setLayers] = useState<Layers>(() => {
    try {
      return { ...DEFAULT, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
    } catch {
      return DEFAULT;
    }
  });
  const toggle = (layer: Layer) => {
    const next = { ...layers, [layer]: !layers[layer] };
    localStorage.setItem(KEY, JSON.stringify(next));
    setLayers(next);
  };
  return [layers, toggle];
}
