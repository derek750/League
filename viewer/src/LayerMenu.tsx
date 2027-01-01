import { LAYERS, type Layer, type Layers } from "./map/layers";

export function LayerMenu({ layers, toggle, art }: { layers: Layers; toggle: (layer: Layer) => void; art: boolean }) {
  return (
    <details className="layers">
      <summary>Show and hide</summary>
      <div>
        {(Object.keys(LAYERS) as Layer[]).map((layer) => (
          <label key={layer}>
            <input type="checkbox" checked={layers[layer]} onChange={() => toggle(layer)} /> {LAYERS[layer]}
          </label>
        ))}
        {art && <p className="legal">Map and champion pictures belong to Riot Games. Ghostline isn't endorsed by Riot Games.</p>}
      </div>
    </details>
  );
}
