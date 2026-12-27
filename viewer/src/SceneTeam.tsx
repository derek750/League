import type { Role, Scene, Team } from "./api";
import { addPlayer, removePlayer, ROLES, setChampion, setHidden, setRole } from "./scene";

type Props = { scene: Scene; team: Team; change: (scene: Scene) => void };

/** One team's five places. Hidden players are left out of the search. */
export function SceneTeam({ scene, team, change }: Props) {
  const players = scene.players.filter((p) => p.team === team);
  const allHidden = players.length > 0 && players.every((p) => p.hidden);
  const at = (role: Role) => players.find((p) => p.role === role);
  return (
    <section className={`team ${team}`} aria-label={team === "us" ? "Us" : "Them"}>
      <h2>
        {team === "us" ? "Us" : "Them"}
        {players.length > 0 && (
          <button className="quiet" onClick={() => change(setHidden(scene, players.map((p) => p.id), !allHidden))}>{allHidden ? "Show" : "Hide"}</button>
        )}
      </h2>
      {ROLES.map((role) => {
        const p = at(role);
        if (!p) {
          return <button key={role} className="quiet add" onClick={() => change(addPlayer(scene, team, role))}>Add {role}</button>;
        }
        return (
          <div key={role} className={`editable ${p.hidden ? "hidden" : ""}`}>
            <select className="role" value={role} aria-label={`${role} role`} onChange={(e) => change(setRole(scene, p.id, e.target.value as Role))}>
              {ROLES.map((r) => <option key={r}>{r}</option>)}
            </select>
            <input value={p.champion} placeholder="Champion" aria-label={`${role} champion`} onChange={(e) => change(setChampion(scene, p.id, e.target.value))} />
            <button className="quiet" onClick={() => change(setHidden(scene, [p.id], !p.hidden))}>{p.hidden ? "Show" : "Hide"}</button>
            <button className="quiet" onClick={() => change(removePlayer(scene, p.id))} aria-label={`Remove ${role}`}>✕</button>
          </div>
        );
      })}
    </section>
  );
}
