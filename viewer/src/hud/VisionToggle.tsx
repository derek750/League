import type { Team } from "../api";

// Blue and red are the colours on screen: "us" is always drawn blue, even when it is really the red side.
const CHOICES: [Team | null, string][] = [["us", "Blue"], ["them", "Red"], [null, "All"]];

export function VisionToggle({ vision, onChange }: { vision: Team | null; onChange: (vision: Team | null) => void }) {
  return (
    <div className="tray vision" role="group" aria-label="Vision" title="Champions, towers and placed wards only. Minions and pro wards are not recorded">
      {CHOICES.map(([team, name]) => (
        <button key={name} className={team ?? "all"} aria-pressed={vision === team} onClick={() => onChange(team)}>{name}</button>
      ))}
    </div>
  );
}
