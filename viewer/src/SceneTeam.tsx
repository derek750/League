import type { Scene, Team } from "./api";
import { portrait } from "./map/art";
import { addPlayer, removePlayer, ROLES, setChampion, setHidden, setRole } from "./scene";
import { I, roleIcon } from "./search/bits";

type Props = { scene: Scene; team: Team; change: (scene: Scene) => void };

export function SceneTeam({ scene, team, change }: Props) {
  const label = team === "us" ? "Blue" : "Red";
  const players = scene.players.filter((p) => p.team === team);
  const allHidden = players.every((p) => p.hidden);
  const toggle = (ids: string[], hidden: boolean, name: string) => {
    const action = `${hidden ? "Show" : "Hide"} ${name}`;
    return <button className="quiet" title={action} aria-label={action} onClick={() => change(setHidden(scene, ids, !hidden))}>{hidden ? "Show" : I.eye}</button>;
  };
  return <section className={`squad ${team}`} aria-label={label}>
    <h2>{label}{players.length > 0 && toggle(players.map((p) => p.id), allHidden, label)}</h2>
    {ROLES.map((role) => {
      const p = players.find((player) => player.role === role);
      const icon = <img className="role" alt="" src={roleIcon(role)} />;
      if (!p) return <button className="add quiet" key={role} onClick={() => change(addPlayer(scene, team, role))}>{icon} + Add {role}</button>;
      const id = `player-${p.id}`;
      return <div key={p.id} className={`member ${p.hidden ? "muted" : ""}`}>
        <button className="edit-player" aria-label={`Edit ${label} ${role}`} popoverTarget={id}>
          {icon}
          {p.champion && <img className="champ" key={p.champion} src={portrait(p.champion)} alt="" onError={(e) => { e.currentTarget.hidden = true; }} />}
          <span>{p.champion || role}</span>
        </button>
        {toggle([p.id], p.hidden, role)}
        <button className="quiet" aria-label={`Options for ${role}`} popoverTarget={id}>•••</button>
        <div popover="auto" id={id} className="drawer player-options">
          <h2>{label} · {role}<button className="quiet" aria-label="Close player" popoverTarget={id} popoverTargetAction="hide">{I.nope}</button></h2>
          <input value={p.champion} placeholder="Champion" aria-label={`${role} champion`} onChange={(e) => change(setChampion(scene, p.id, e.target.value))} />
          <div className="roles">{ROLES.map((r) => <button key={r} aria-label={r} title={r} aria-pressed={role === r}
            onClick={() => change(setRole(scene, p.id, r))}><img className="role" alt="" src={roleIcon(r)} /></button>)}</div>
          <button onClick={() => change(removePlayer(scene, p.id))}>{I.bin} Remove {role}</button>
        </div>
      </div>;
    })}
  </section>;
}
