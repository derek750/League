import { Picker } from "./search/bits";
import type { Method, Scene } from "./api";

const EVENTS = { kill: "a kill", tower: "a tower", dragon: "a dragon", baron: "Baron", herald: "Herald", grub: "Voidgrubs" };
const METHODS: Record<Method, string> = { mixed: "Best", simple: "Simple" };

type Props = {
  scene: Scene; change: (scene: Scene) => void; methods: Method[]; method: Method; setMethod: (m: Method) => void;
  otherGames: boolean; setOtherGames: (other: boolean) => void;
  anyRole: boolean; setAnyRole: (any: boolean) => void; busy: boolean; onSearch: () => void;
};

export function SearchPanel({ scene, change, methods, method, setMethod, otherGames, setOtherGames, anyRole, setAnyRole, busy, onSearch }: Props) {
  const searched = scene.players.filter((p) => !p.hidden).length;
  const minute = (i: 0 | 1, value: string) => {
    if (value === "") return change({ ...scene, clock: null });
    const clock: [number, number] = scene.clock ? [...scene.clock] : [0, 3600];
    clock[i] = Math.max(0, Math.round(Number(value) * 60));
    change({ ...scene, clock });
  };
  const options = [{ value: "", name: "Any event" }, ...Object.entries(EVENTS).map(([value, name]) => ({ value, name }))];
  return (
    <section className="search">
      <h2>Similar moments</h2>
      <p className="sub">{searched ? `Matching paths for ${searched} visible player${searched === 1 ? "" : "s"} over ${scene.seconds} s.` : "Add or show a player to search."}</p>
      {scene.origin && (
        <label><input type="checkbox" checked={otherGames} onChange={(e) => setOtherGames(e.target.checked)} /> Other games only</label>
      )}
      <label><input type="checkbox" checked={anyRole} onChange={(e) => setAnyRole(e.target.checked)} /> Match any role</label>
      <div className="row">
        Minutes
        <input type="number" min={0} aria-label="From minute" value={scene.clock ? scene.clock[0] / 60 : ""} placeholder="0" onChange={(e) => minute(0, e.target.value)} />
        to
        <input type="number" min={0} aria-label="To minute" value={scene.clock ? scene.clock[1] / 60 : ""} placeholder="any" onChange={(e) => minute(1, e.target.value)} />
      </div>
      <Picker label="Event" chosen={Math.max(0, options.findIndex((o) => o.value === scene.contains[0]))}
        options={options} onChoose={(value) => change({ ...scene, contains: value ? [value] : [] })} />
      {methods.length > 1 && <Picker label="Method" chosen={Math.max(0, methods.indexOf(method))}
        options={methods.map((value) => ({ value, name: METHODS[value] }))} onChoose={setMethod} />}
      <button
        className="main" disabled={!searched || busy} onClick={onSearch}
        title={searched ? `Compares the paths of ${searched} player${searched > 1 ? "s" : ""}. Hidden players, champions and drawings don't count.` : "Add a player to search"}
      >
        {busy ? "Searching…" : "Find similar moments"}
      </button>
    </section>
  );
}
