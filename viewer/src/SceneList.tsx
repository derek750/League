import type { SceneSummary } from "./api";

type Props = { scenes: SceneSummary[]; openId: string | null; onNew: () => void; onOpen: (id: string) => void; onDelete: (scene: SceneSummary) => void };

export function SceneList({ scenes, openId, onNew, onOpen, onDelete }: Props) {
  return (
    <>
      <button onClick={onNew}>New scene</button>
      {scenes.length === 0 && <p className="empty">Nothing saved yet. Scenes stay on this computer.</p>}
      <ul className="list">
        {scenes.map((s) => (
          <li key={s.id} className="saved">
            <button className={s.id === openId ? "open" : ""} onClick={() => onOpen(s.id)}>
              <strong>{s.name}</strong>
              <span className="sub">{new Date(s.saved_at).toLocaleString()}</span>
            </button>
            <button className="quiet" onClick={() => onDelete(s)} aria-label={`Delete ${s.name}`}>✕</button>
          </li>
        ))}
      </ul>
    </>
  );
}
