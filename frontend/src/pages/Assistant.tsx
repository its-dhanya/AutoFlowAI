import { Bot, ChevronDown, LoaderCircle, SendHorizontal, Wrench } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import type { AssistantInfo, ChatTurn } from "../types/assistant";
import { errorText } from "../utils/ops";

const SUGGESTIONS = [
  "Which repair orders are currently blocked?",
  "What happens if the transfer is delayed by two hours?",
  "How much does AutoFlow improve on-time completion?",
  "Which technician can handle the first blocked order?",
];

function Turn({ turn }: { turn: ChatTurn }) {
  return (
    <div className={`chat-turn chat-${turn.role}${turn.error ? " chat-error" : ""}`}>
      <div className="chat-bubble">
        <p>{turn.content}</p>
        {turn.note && <p className="rc-muted chat-note">{turn.note}</p>}
      </div>
      {turn.calls && turn.calls.length > 0 && (
        <details className="chat-tools">
          <summary>
            <Wrench size={13} aria-hidden="true" /> Used {turn.calls.length} backend tool
            {turn.calls.length > 1 ? "s" : ""} <ChevronDown size={13} aria-hidden="true" />
          </summary>
          <ul>
            {turn.calls.map((c, i) => (
              <li key={`${i}-${c.name}`}>
                <code>
                  {c.name}({Object.entries(c.input).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})
                </code>
                <span className="rc-muted">{c.summary}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function Assistant() {
  const [info, setInfo] = useState<AssistantInfo | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    api.getAssistantInfo(controller.signal).then(setInfo).catch(() => undefined);
    return () => controller.abort();
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [turns, busy]);

  const ask = async (question: string) => {
    const q = question.trim();
    if (!q || busy) return;
    const history = turns.filter((t) => !t.error).map((t) => ({ role: t.role, content: t.content }));
    setTurns((t) => [...t, { role: "user", content: q }]);
    setText("");
    setBusy(true);
    try {
      const r = await api.askAssistant(q, history);
      setTurns((t) => [
        ...t,
        { role: "assistant", content: r.answer, calls: r.tool_calls, mode: r.mode, note: r.note },
      ]);
    } catch (error: unknown) {
      setTurns((t) => [...t, { role: "assistant", content: errorText(error, "The assistant could not answer."), error: true }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rc-page chat-page">
      <div className="rc-topbar">
        <div className="rc-source">
          <Bot size={15} aria-hidden="true" />
          <span>
            {info?.mode === "llm" ? `Language model · ${info.model}` : info ? "Offline mode (no API key): fixed patterns" : "Assistant"}
          </span>
          <span className="rc-dot" />
          <span>Answers come from backend tools, not from memory</span>
        </div>
      </div>

      <section className="dashboard-panel chat-panel" aria-label="Conversation">
        {turns.length === 0 && (
          <div className="chat-empty">
            <h2>Ask about today’s floor</h2>
            <p className="rc-muted">
              Blocked orders, why a source was chosen, what a transfer delay would do, who can do a job. Each answer
              lists the backend tools it called.
            </p>
            <div className="chat-suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s} type="button" className="dashboard-button" onClick={() => void ask(s)} disabled={busy}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        {turns.map((t, i) => (
          <Turn key={`${i}-${t.role}`} turn={t} />
        ))}
        {busy && (
          <p className="rc-muted">
            <LoaderCircle className="dashboard-spinner" size={14} /> Checking the planner…
          </p>
        )}
        <div ref={end} />
      </section>

      <form
        className="chat-form"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(text);
        }}
      >
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Ask, e.g. Why was D2 selected for RO-U009879?"
          aria-label="Question"
          disabled={busy}
        />
        <button className="dashboard-button" type="submit" disabled={busy || !text.trim()}>
          <SendHorizontal size={15} aria-hidden="true" /> Send
        </button>
      </form>
    </div>
  );
}

export default Assistant;
