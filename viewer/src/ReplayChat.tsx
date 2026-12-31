import { useRef, useState, type FormEvent } from "react";
import type { Clip, ScenarioIntent } from "./api";
import { clock } from "./playback";
import type { Moment, Reply, Window } from "./replayAnswers";
import { dispatch } from "./replayPlanner";
import "./replayChat.css";

type Exchange = { message: string; at: number; reply: Reply };
export type ChatLog = { exchanges: Exchange[]; add: (turn: Exchange) => void };

// Keep the same conversation when the coach opens a branch and returns.
export function useChatLog(): ChatLog {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  return { exchanges, add: (turn) => setExchanges((old) => [...old, turn]) };
}

type Props = {
  clip: Clip; now: number; scene: Window; log: ChatLog;
  pause: () => void; seek: (second: number) => void;
  order: (message: string, intent: ScenarioIntent, second: number) => void;
  projection?: Moment["projection"]; onPending?: (value: boolean) => void;
};

export function ReplayChat({ clip, now, scene, log, pause, seek, order, projection, onPending }: Props) {
  const [text, setText] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");
  const [proposal, setProposal] = useState<{ text: string; intent: ScenarioIntent; at: number } | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const latest = log.exchanges.at(-1);
  const mid = clip.players.find((who) => who.role === "mid" && who.team === "them")?.champion;
  const starters = mid ? ["How much gold does " + mid + " get mid here?", "Analyze this play"] : ["Who’s ahead?", "Analyze this play"];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const message = text.trim();
    if (!message || waiting) return;
    const at = now;
    pause();
    setWaiting(true);
    onPending?.(true);
    setError("");
    setProposal(null);
    try {
      const result = await dispatch(message, { clip, now: at, scene, previous: latest?.reply.context, projection });
      if (result.type === "reply") {
        log.add({ message, at, reply: result.reply });
      } else {
        // A proposal needs a coach click before it can open or change a branch.
        setProposal({ text: message, at, intent: result.intent });
      }
      setText("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Please rephrase the question.");
    } finally {
      setWaiting(false);
      onPending?.(false);
    }
  };
  const render = ({ message, reply, at }: Exchange) => (
    <div className="conversation-turn">
      <p className="coach-message">{message}</p>
      <div className="coach-answer">
        <small>{reply.context.metrics.includes("projection") ? "Hypothetical" : "Original replay"} · {clock(at)}</small>
        <p>{reply.answer}</p>
        {reply.details.length > 0 && <details>
          <summary>How I got this</summary>
          {reply.details.map((detail, i) => <p key={i}>{detail}</p>)}
        </details>}
        <div className="chat-jump">
          {reply.jumps.filter((t) => t >= scene.from && t <= scene.to).map((t) =>
            <button key={t} onClick={() => { pause(); seek(t); }} title={"Go to " + clock(t)}>{clock(t)} ↗</button>)}
        </div>
      </div>
    </div>
  );
  return (
    <section className="replay-assistant" aria-label="Replay chat">
      <h2>Replay chat <time>{clock(now)}</time></h2>
      {log.exchanges.length > 1 && <details className="chat-older">
        <summary>Earlier answers ({log.exchanges.length - 1})</summary>
        {log.exchanges.slice(0, -1).map((turn, i) => <div key={i}>{render(turn)}</div>)}
      </details>}
      <div role="log" aria-live="polite" aria-busy={waiting}>
        {latest && render(latest)}
        {proposal && <div className="conversation-turn">
          <p className="coach-message">{proposal.text}</p>
          <p>Preview these changes from {clock(proposal.at)}?</p>
          <button className="main" onClick={() => {
            try {
              order(proposal.text, proposal.intent, proposal.at);
              setProposal(null);
              setError("");
            } catch (e) {
              setError(e instanceof Error ? e.message : "Check those orders.");
            }
          }}>{projection ? "Update hypothetical" : "Create hypothetical"}</button>
          <button className="quiet" onClick={() => { setText(proposal.text); setProposal(null); }}>Edit</button>
        </div>}
      </div>
      {error && <p role="alert">{error}</p>}
      <form onSubmit={submit}>
        <textarea aria-label="Ask about this replay" ref={input} rows={2} disabled={waiting} value={text}
          placeholder="Ask about this moment or try a what-if…"
          onFocus={pause} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }
          }} />
        <button className="main" disabled={!text.trim() || waiting}>{waiting ? "Reading…" : "Send"}</button>
      </form>
      {!latest && !proposal && <div className="chat-examples">
        {starters.map((s) => <button key={s} onClick={() => { setText(s); input.current?.focus(); }}>{s}</button>)}
      </div>}
      <small>Common questions run locally. Other requests send just your message to OpenRouter.</small>
    </section>
  );
}
