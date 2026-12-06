import { MessageSquareText, X } from "lucide-react";
import { useEffect, useState } from "react";
import AssistantChat from "./AssistantChat";
import { ASK_EVENT } from "./ask";

/** The assistant as a corner chat: available on every page, keeps its conversation while you move around. */
export default function AssistantDock() {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState<string | null>(null);

  useEffect(() => {
    const onAsk = (e: Event) => {
      setOpen(true);
      const q = (e as CustomEvent<{ q?: string }>).detail?.q;
      if (q) setPending(q);
    };
    window.addEventListener(ASK_EVENT, onAsk);
    return () => window.removeEventListener(ASK_EVENT, onAsk);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <>
      <section className={`dock-panel${open ? " dock-open" : ""}`} aria-label="AI assistant" aria-hidden={!open}>
        <header>
          <strong><MessageSquareText size={16} aria-hidden="true" /> AI Assistant</strong>
          <button type="button" onClick={() => setOpen(false)} aria-label="Close assistant"><X size={16} /></button>
        </header>
        <AssistantChat pending={pending} onConsumed={() => setPending(null)} />
      </section>
      {!open && (
        <button type="button" className="dock-fab" onClick={() => setOpen(true)} aria-label="Open AI assistant">
          <MessageSquareText size={20} aria-hidden="true" /> Ask AI
        </button>
      )}
    </>
  );
}
