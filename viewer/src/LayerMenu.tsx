import { LAYERS, type Layer, type Layers } from "./map/layers";

export function LayerMenu({ layers, toggle }: { layers: Layers; toggle: (layer: Layer) => void }) {
  return (
    <details className="layers">
      <summary>Show and hide</summary>
      <div>
        {(Object.keys(LAYERS) as Layer[]).map((layer) => (
          <label key={layer}>
            <input type="checkbox" checked={layers[layer]} onChange={() => toggle(layer)} /> {LAYERS[layer]}
          </label>
        ))}
      </div>
    </details>
  );
}
