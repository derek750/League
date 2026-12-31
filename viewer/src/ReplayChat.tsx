import { createPortal } from "react-dom";
import { useLayoutEffect, useRef, useState, type FormEvent } from "react";
import type { Clip, ScenarioIntent } from "./api";
import { clock } from "./playback";
import type { Moment, Reply, Window } from "./replayAnswers";
import "./replayChat.css";

type Exchange = { message: string; at: number; reply?: Reply; status?: string };
export type ChatLog = { exchanges: Exchange[]; add: (turn: Exchange) => void };

// Keep the same conversation when the coach opens a branch and returns.
export function useChatLog(): ChatLog {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  return { exchanges, add: (turn) => setExchanges((old) => [...old, turn]) };
}

type Props = {
  host: HTMLElement | null;
  clip: Clip; now: number; scene: Window; log: ChatLog;
  pause: () => void; seek: (second: number) => void;
  order: (message: string, intent: ScenarioIntent, second: number) => void;
  branchNote?: string; projection?: Moment["projection"]; onPending?: (value: boolean) => void;
};

export function ReplayChat({ branchNote, host, clip, now, scene, log, pause, seek, order, projection, onPending }: Props) {
  const [text, setText] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");
  const [proposal, setProposal] = useState<{ text: string; intent: ScenarioIntent; at: number } | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const previous = log.exchanges.findLast((turn) => turn.reply)?.reply?.context;
  const [info, setInfo] = useState(false);
  const [sending, setSending] = useState("");
  useLayoutEffect(() => {
    if (thread.current) thread.current.scrollTop = thread.current.scrollHeight;
  }, [log.exchanges, proposal, waiting, error, host, branchNote]);
  const mid = clip.players.find((who) => who.role === "mid" && who.team === "them")?.champion;
  const starters = mid ? ["How much gold does " + mid + " get mid here?", "Analyze this play"] : ["Who’s ahead?", "Analyze this play"];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const message = text.trim();
    if (!message || waiting) return;
    const at = now;
    pause();
    setSending(message);
    setText("");
    setWaiting(true);
    onPending?.(true);
    setError("");
    setProposal(null);
    try {
      const { dispatch } = await import("./replayPlanner");
      const result = await dispatch(message, { clip, now: at, scene, previous, projection });
      if (result.type === "reply") {
        log.add({ message, at, reply: result.reply });
      } else {
        // A proposal needs a coach click before it can open or change a branch.
        setProposal({ text: message, at, intent: result.intent });
      }
    } catch (e) {
      setText(message);
      setError(e instanceof Error ? e.message : "Please rephrase the question.");
    } finally {
      setWaiting(false);
      onPending?.(false);
    }
  };
  if (!host) return null;
  const edit = (value: string) => {
    setText(value);
    setError("");
    setProposal(null);
    input.current?.focus();
  };
  const confirm = () => {
    if (!proposal) return;
    try {
      order(proposal.text, proposal.intent, proposal.at);
      log.add({ message: proposal.text, at: proposal.at, status: projection ? "Updated hypothetical" : "Opened hypothetical" });
      setProposal(null);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check those orders.");
    }
  };
  return createPortal(
    <section className="replay-assistant" aria-label="Replay chat">
      <header>
        <h2>{projection ? "Hypothetical" : "Replay chat"}</h2>
        <time>{clock(now)}</time>
        <button type="button" className="chat-info" aria-label="How messages are processed"
          aria-expanded={info} onClick={() => setInfo(!info)}>ⓘ</button>
      </header>
      <div role="log" ref={thread} aria-live="polite" aria-busy={waiting}>
        {!log.exchanges.length && !proposal && !waiting && !error && <div className="chat-examples">
          <h3>What do you want to explore?</h3>
          {[...starters, projection ? "Analyze this hypothetical" : "What if Blue mid goes top?"].map((s) =>
            <button key={s} onClick={() => edit(s)}>{s}</button>)}
        </div>}
        {log.exchanges.map(({ message, reply, at, status }, i) => (
          <article className="conversation-turn" key={i}>
            <p className="coach-message">{message}</p>
            {status && <small>{status} · {clock(at)}</small>}
            {reply && <div className="coach-answer">
              <small>{reply.context.metrics.includes("projection") ? "Hypothetical" : "Original replay"} · {clock(at)}</small>
              <p>{reply.answer}</p>
              {reply.details.length > 0 && <details>
                <summary>How I got this</summary>
                {reply.details.map((detail, j) => <p key={j}>{detail}</p>)}
              </details>}
              <div className="chat-jump">
                {reply.jumps.filter((t) => t >= scene.from && t <= scene.to).map((t) =>
                  <button key={t} onClick={() => { pause(); seek(t); }} title={"Go to " + clock(t)}>{clock(t)} ↗</button>)}
              </div>
            </div>}
          </article>
        ))}
        {branchNote && log.exchanges.at(-1)?.status && <p className="chat-branch">{branchNote}</p>}
        {waiting && <><p className="coach-message">{sending}</p><small>Thinking…</small></>}
        {proposal && <div className="conversation-turn">
          <p className="coach-message">{proposal.text}</p>
          <p>{projection ? "Update the plan" : "Preview this change"} from {clock(proposal.at)}?</p>
          {proposal.intent.orders.filter((step) => step.target === "inner" || step.target === "outer").map((step, i) =>
            <small key={i}>{step.actors.join(", ") || "Previous players"} → {step.lane} {step.target} turret</small>)}
          <div className="chat-actions">
            <button className="main" onClick={confirm}>{projection ? "Update hypothetical" : "Create hypothetical"}</button>
            <button onClick={() => edit(proposal.text)}>Edit</button>
          </div>
        </div>}
        {error && <p role="alert">{error}</p>}
      </div>
      <div className="chat-bottom">
        {info && <p className="sub">Common requests run locally. For other requests OpenRouter receives your current message.</p>}
        <form onSubmit={submit}>
          <textarea aria-label="Ask about this replay" ref={input} rows={2} readOnly={waiting} value={text}
            placeholder="Ask about this play…" onFocus={pause} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }} />
          <button type="submit" aria-label="Send" title="Send message" disabled={!text.trim() || waiting}>
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
              <path d="M10 16V4m-6 6 6-6 6 6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </form>
      </div>
    </section>, host,
  );
}
