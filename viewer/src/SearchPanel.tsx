import type { Method, Scene } from "./api";

const EVENTS = { kill: "a kill", tower: "a tower", dragon: "a dragon", baron: "Baron", herald: "Herald", grub: "Voidgrubs" };
const METHODS: Record<Method, string> = { mixed: "Best", simple: "Simple" };

type Props = {
  scene: Scene; change: (scene: Scene) => void; methods: Method[]; method: Method; setMethod: (m: Method) => void;
  anyRole: boolean; setAnyRole: (any: boolean) => void; busy: boolean; onSearch: () => void;
};

export function SearchPanel({ scene, change, methods, method, setMethod, anyRole, setAnyRole, busy, onSearch }: Props) {
  const searched = scene.players.filter((p) => !p.hidden).length;
  const minute = (i: 0 | 1, value: string) => {
    if (value === "") return change({ ...scene, clock: null });
    const clock: [number, number] = scene.clock ? [...scene.clock] : [0, 3600];
    clock[i] = Math.max(0, Math.round(Number(value) * 60));
    change({ ...scene, clock });
  };
  return (
    <section className="search">
      <button className="main" disabled={!searched || busy} onClick={onSearch}>{busy ? "Searching…" : "Find similar moments"}</button>
      <p className="sub">
        {searched ? `Looks for the paths of ${searched} player${searched > 1 ? "s" : ""}. ` : "Add a player to search. "}
        {searched < scene.players.length && "Hidden players are left out. "}
        Champions, minions, wards, buildings and drawings don't count.
      </p>
      <label><input type="checkbox" checked={anyRole} onChange={(e) => setAnyRole(e.target.checked)} /> Any role can play each part</label>
      <div className="row">
        Minutes
        <input type="number" min={0} aria-label="From minute" value={scene.clock ? scene.clock[0] / 60 : ""} placeholder="0" onChange={(e) => minute(0, e.target.value)} />
        to
        <input type="number" min={0} aria-label="To minute" value={scene.clock ? scene.clock[1] / 60 : ""} placeholder="any" onChange={(e) => minute(1, e.target.value)} />
      </div>
      <label className="row">
        With
        <select value={scene.contains[0] ?? ""} onChange={(e) => change({ ...scene, contains: e.target.value ? [e.target.value] : [] })}>
          <option value="">anything</option>
          {Object.entries(EVENTS).map(([kind, name]) => <option key={kind} value={kind}>{name}</option>)}
        </select>
      </label>
      {methods.length > 1 && (
        <label className="row">
          Search
          <select value={method} onChange={(e) => setMethod(e.target.value as Method)}>
            {methods.map((m) => <option key={m} value={m}>{METHODS[m]}</option>)}
          </select>
        </label>
      )}
    </section>
  );
}
