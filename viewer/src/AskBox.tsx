import { useState } from "react";

const LONGEST = 300; // the same as [ask] in config.toml

type Props = { busy: boolean; onAsk: (text: string) => void };

/** Find a play by describing it. The drawing isn't used. */
export function AskBox({ busy, onAsk }: Props) {
  const [text, setText] = useState("");
  return (
    <form
      className="ask"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim() && !busy) onAsk(text);
      }}
    >
      <input
        type="search" aria-label="Describe a play" placeholder="Describe a play" maxLength={LONGEST}
        title="Such as: back off from dragon and traded for baron" value={text} onChange={(e) => setText(e.target.value)}
      />
      <button className="main" disabled={busy || !text.trim()}>{busy ? "Searching…" : "Find"}</button>
      <p className="sub">Your words are sent to Claude through OpenRouter. The drawing isn't used.</p>
    </form>
  );
}
