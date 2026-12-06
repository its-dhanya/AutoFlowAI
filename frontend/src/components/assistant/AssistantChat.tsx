import { Bot, CheckCircle2, ChevronDown, LoaderCircle, SendHorizontal, Wrench, Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import type { AssistantInfo, AssistantToolCall, ChatTurn } from "../../types/assistant";
import { errorText } from "../../utils/ops";

const SUGGESTIONS = [
  "Which repair orders are currently blocked?",
  "What happens if the transfer is delayed by two hours?",
  "How much does AutoFlow improve on-time completion?",
  "Which technician can handle the first blocked order?",
];

type WhatIf = { dealer: string; part: string; minutes: number; scenario: string };

function whatIfOf(calls?: AssistantToolCall[]): WhatIf | null {
  const c = calls?.find((x) => x.name === "what_if_transfer_delay");
  const r = c?.result as Partial<WhatIf> | undefined;
  return r && r.dealer && r.part && r.minutes ? (r as WhatIf) : null;
}

/** The assistant only simulates; applying a what-if is a separate, confirmed step that still ends in a manager's approval. */
function ActionCard({ w }: { w: WhatIf }) {
  const [step, setStep] = useState<"idle" | "confirm" | "busy" | "done" | "error">("idle");
  const [msg, setMsg] = useState("");
  const apply = async () => {
    setStep("busy");
    try {
      const r = await api.createDisruption({ kind: "transfer_delay", dealer: w.dealer, part: w.part, minutes: w.minutes });
      setMsg(`Replan proposed: ${r.changes.length} jobs move, late jobs ${r.proposal.kpis.late_orders}. Nothing is final until you approve it.`);
      setStep("done");
    } catch (error: unknown) {
      setMsg(errorText(error, "The replan could not be created."));
      setStep("error");
    }
  };
  return (
    <div className="chat-action">
      <div><Zap size={15} aria-hidden="true" /> <strong>Make this real?</strong> <span className="rc-muted">{w.scenario}</span></div>
      {step === "idle" && <button type="button" className="dashboard-button" onClick={() => setStep("confirm")}>Apply to today’s plan…</button>}
      {step === "confirm" && (
        <div className="chat-confirm">
          <span>This releases the approved plan and proposes a replan. You will review it and approve it in the Recovery Center.</span>
          <button type="button" className="rc-primary" onClick={() => void apply()}>Yes, create the replan</button>
          <button type="button" className="dashboard-button" onClick={() => setStep("idle")}>Cancel</button>
        </div>
      )}
      {step === "busy" && <span className="rc-muted"><LoaderCircle className="dashboard-spinner" size={14} /> Replanning…</span>}
      {step === "done" && <span className="chat-done"><CheckCircle2 size={15} aria-hidden="true" /> {msg} <Link to="/recovery-center">Review in Recovery Center</Link></span>}
      {step === "error" && <span className="rc-bad-text">{msg}</span>}
    </div>
  );
}

function Turn({ turn }: { turn: ChatTurn }) {
  const whatIf = turn.role === "assistant" && !turn.error ? whatIfOf(turn.calls) : null;
  return (
    <div className={`chat-turn chat-${turn.role}${turn.error ? " chat-error" : ""}`}>
      <div className="chat-bubble">
        <p>{turn.content}</p>
        {turn.note && <p className="rc-muted chat-note">{turn.note}</p>}
      </div>
      {whatIf && <ActionCard w={whatIf} />}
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

export default function AssistantChat({ pending, onConsumed }: { pending: string | null; onConsumed: () => void }) {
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
      setTurns((t) => [...t, { role: "assistant", content: r.answer, calls: r.tool_calls, mode: r.mode, note: r.note }]);
    } catch (error: unknown) {
      setTurns((t) => [...t, { role: "assistant", content: errorText(error, "The assistant could not answer."), error: true }]);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (pending) {
      onConsumed();
      void ask(pending);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending]);

  return (
    <div className="dock-chat">
      <div className="dock-mode">
        <Bot size={14} aria-hidden="true" />
        {info?.mode === "llm" ? `Language model · ${info.model}` : info ? "Offline mode: fixed patterns" : "Assistant"}
        <span className="rc-dot" /> answers come from backend tools
      </div>
      <div className="dock-scroll">
        {turns.length === 0 && (
          <div className="chat-empty">
            <h2>Ask about today’s floor</h2>
            <p className="rc-muted">Blocked orders, why a source was chosen, what a transfer delay would do, who can do a job.</p>
            <div className="chat-suggestions">
              {SUGGESTIONS.map((q) => (
                <button key={q} type="button" className="dashboard-button" onClick={() => void ask(q)} disabled={busy}>{q}</button>
              ))}
            </div>
          </div>
        )}
        {turns.map((t, i) => <Turn key={`${i}-${t.role}`} turn={t} />)}
        {busy && <p className="rc-muted"><LoaderCircle className="dashboard-spinner" size={14} /> Checking the planner…</p>}
        <div ref={end} />
      </div>
      <form className="chat-form" onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask, e.g. Why was D2 selected?" aria-label="Question" disabled={busy} />
        <button className="dashboard-button" type="submit" disabled={busy || !text.trim()} aria-label="Send">
          <SendHorizontal size={15} aria-hidden="true" />
        </button>
      </form>
    </div>
  );
}
