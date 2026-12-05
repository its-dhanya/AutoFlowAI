import { ArrowRight, Bell, MapPin } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useOperationsState } from "../../hooks/useOperationsState";

type HeaderProps = {
  title: string;
  next?: { label: string; to: string };
};

type Note = { id: string; tone: "bad" | "warn" | "info"; text: string; link?: string };

const SEEN_KEY = "autoflow.notifications.seen";

function Header({ title, next }: HeaderProps) {
  const { state } = useOperationsState(15000);
  const s = state.data;
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState<string[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(SEEN_KEY) ?? "[]") as string[];
    } catch {
      return [];
    }
  });
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const notes: Note[] = [];
  if (s) {
    if (s.pending)
      notes.push({ id: "pending", tone: "bad", text: "A disruption needs a replan approval.", link: "/recovery-center" });
    if (s.replan_needed)
      notes.push({ id: `replan-${s.ros.length}`, tone: "warn", text: "New orders arrived after the plan was approved.", link: "/recovery-center" });
    if (!s.approved && s.shortages.blocked.length)
      notes.push({
        id: `short-${s.shortages.blocked.length}`,
        tone: "warn",
        text: `${s.shortages.blocked.length} repair orders are waiting on parts. No recovery plan approved yet.`,
        link: "/recovery-center",
      });
    s.events
      .slice(-8)
      .reverse()
      .forEach((e, i) =>
        notes.push({
          id: `ev-${s.events.length - i}-${e}`,
          tone: e.startsWith("DISRUPTION") ? "bad" : "info",
          text: e,
        }),
      );
  }
  const unseen = notes.filter((n) => !seen.includes(n.id)).length;

  const toggle = () => {
    if (!open && notes.length) {
      const ids = notes.map((n) => n.id);
      setSeen(ids);
      localStorage.setItem(SEEN_KEY, JSON.stringify(ids));
    }
    setOpen(!open);
  };

  return (
    <header className="workspace-header">
      <div className="header-title">
        <span className="header-eyebrow">AUTOMOTIVE OPERATIONS</span>
        <h1>{title}</h1>
      </div>

      <div className="header-actions">
        {next && (
          <Link className="header-next" to={next.to}>
            {next.label} <ArrowRight size={15} aria-hidden="true" />
          </Link>
        )}
        <div className="workshop-context">
          <MapPin size={17} strokeWidth={1.8} aria-hidden="true" />
          <div>
            <span className="context-label">WORKSPACE</span>
            <span className="context-name">Main Workshop</span>
          </div>
        </div>
        <div className="notify" ref={box}>
          <button
            className="notification-button"
            type="button"
            aria-label={unseen ? `Notifications, ${unseen} new` : "Notifications"}
            aria-expanded={open}
            onClick={toggle}
          >
            <Bell size={19} strokeWidth={1.8} aria-hidden="true" />
            {unseen > 0 && <span className="notification-dot" aria-hidden="true" />}
          </button>
          {open && (
            <div className="notify-panel" role="dialog" aria-label="Notifications">
              <strong className="notify-title">Notifications</strong>
              {notes.length === 0 ? (
                <p className="notify-empty">
                  {state.status === "error" ? `Unavailable: ${state.message}` : "Nothing new on the floor."}
                </p>
              ) : (
                <ul>
                  {notes.map((n) => (
                    <li key={n.id} className={`notify-${n.tone}`}>
                      {n.link ? (
                        <Link to={n.link} onClick={() => setOpen(false)}>
                          {n.text}
                        </Link>
                      ) : (
                        n.text
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

export default Header;
