import { Bar, LoadingBars } from "../ui/Loading";
import { ArrowRight, CheckCircle2, CircleAlert, Clock3, LoaderCircle, Radio, TriangleAlert } from "lucide-react";
import { Link } from "react-router-dom";
import { useState } from "react";
import { useOperationsState } from "../../hooks/useOperationsState";
import { api } from "../../services/api";
import RecoveryHistory from "../recovery/RecoveryHistory";
import { POLICY_LABEL, count } from "../../utils/ops";

/** Today's floor at the home dealer, from the recovery planner (polled, so live orders show up). */
export interface Utilization {
  tech: number | null;
  bay: number | null;
  note?: string;
}

type Attention = { id: string; tone: "bad" | "warn"; text: string; action: string };

function TodayPanel({ dealerId, utilization }: { dealerId?: string; utilization?: Utilization }) {
  const { state, refresh } = useOperationsState(10000);
  const [switching, setSwitching] = useState(false);
  const [switchError, setSwitchError] = useState<string | null>(null);
  const s = state.data;
  const planned = s?.source?.dealer ?? s?.home;

  if (s && dealerId && planned && dealerId !== planned) {
    const switchTo = async () => {
      if (s.approved && !window.confirm(`Switch recovery to ${dealerId}? The approved plan for ${planned} is discarded.`))
        return;
      setSwitching(true);
      setSwitchError(null);
      try {
        await api.reset(dealerId);
        await refresh();
      } catch (error: unknown) {
        setSwitchError(error instanceof Error ? error.message : `Could not load ${dealerId}.`);
      } finally {
        setSwitching(false);
      }
    };
    return (
      <section className="dashboard-panel" aria-label="Today">
        <div className="rc-source">
          <Radio size={14} aria-hidden="true" />
          <span>
            Recovery is currently planning <strong>{planned}</strong>’s day. Load <strong>{dealerId}</strong> to see its
            orders, parts shortages and plan.
          </span>
          <button className="dashboard-button" type="button" onClick={() => void switchTo()} disabled={switching}>
            {switching ? <LoaderCircle className="dashboard-spinner" size={14} /> : null}
            Plan {dealerId}
          </button>
        </div>
        {switchError && <p className="rc-bad-text">{switchError}</p>}
      </section>
    );
  }

  if (!s) {
    return (
      <section className="dashboard-panel" aria-label="Today">
        {state.status === "error" ? (
          <p className="rc-bad-text">Today’s floor is unavailable: {state.message}</p>
        ) : (
          <LoadingBars label="Loading today’s floor…" rows={4} />
        )}
      </section>
    );
  }

  const live = s.ros.filter((r) => r.live).length;
  const approved = s.approved;
  const k = s.kpis;
  const src = s.source;
  const blocked = s.shortages.blocked.length;
  const wait = (v: number | null | undefined) => v === null || v === undefined;
  const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v.toFixed(1)}%`);

  const attention: Attention[] = [];
  if (s.pending)
    attention.push({ id: "pending", tone: "bad", text: "A disruption replan is waiting for your approval.", action: "Review replan" });
  if (s.replan_needed)
    attention.push({ id: "new", tone: "warn", text: "New orders arrived after the plan was approved and are not on the schedule yet.", action: "Replan" });
  if (!approved && blocked > 0)
    attention.push({
      id: "blocked",
      tone: "bad",
      text: `${blocked} repair order${blocked > 1 ? "s are" : " is"} waiting on parts and no recovery plan is approved.`,
      action: "Generate a plan",
    });
  if (approved && k.late_orders > 0)
    attention.push({
      id: "late",
      tone: "warn",
      text: `${k.late_orders} job${k.late_orders > 1 ? "s are" : " is"} still projected to finish late.`,
      action: "Review schedule",
    });
  const dataSource = src ? (src.source === "db" ? "Cloud SQL" : src.source === "dataset" ? "Dataset CSVs" : "Demo data") : "";

  return (
    <section className="ct-today" aria-labelledby="today-heading">
      <div className="ct-today-head">
        <div>
          <span className="dashboard-panel-eyebrow">
            {src?.dealer ?? s.home}
            {src?.date ? ` · ${src.date}` : ""}
            {dataSource ? ` · ${dataSource}` : ""}
          </span>
          <h2 id="today-heading">Today’s floor</h2>
        </div>
        <Link className="today-link" to="/recovery-center">
          Open Recovery Center <ArrowRight size={14} aria-hidden="true" />
        </Link>
      </div>

      <div className="ct-attention" aria-label="Needs attention">
        {attention.length === 0 ? (
          <div className="ct-attn ct-attn-ok">
            <CheckCircle2 size={17} aria-hidden="true" />
            <span>All clear: every order is scheduled and its parts are sourced.</span>
          </div>
        ) : (
          attention.map((a) => (
            <div key={a.id} className={`ct-attn ct-attn-${a.tone}`}>
              {a.tone === "bad" ? <CircleAlert size={17} aria-hidden="true" /> : <TriangleAlert size={17} aria-hidden="true" />}
              <span>{a.text}</span>
              <Link className="ct-attn-action" to="/recovery-center">
                {a.action} <ArrowRight size={13} aria-hidden="true" />
              </Link>
            </div>
          ))
        )}
      </div>

      <div className="today-grid">
        <div className="rc-kpi">
          <span>Repair orders today</span>
          <strong>{count(s.ros.length)}</strong>
        </div>
        <div className={`rc-kpi ${approved ? "rc-kpi-good" : blocked ? "rc-kpi-bad" : ""}`}>
          <span>Waiting on parts</span>
          <strong>{approved ? "0 · sourced" : count(blocked)}</strong>
        </div>
        <div className={`rc-kpi ${k.late_orders ? "rc-kpi-bad" : "rc-kpi-good"}`}>
          <span>{approved ? "Late jobs (plan)" : "Late jobs (no recovery)"}</span>
          <strong>{count(k.late_orders)}</strong>
          <small>{k.scheduled} of {k.repair_orders} scheduled</small>
        </div>
        <div className="rc-kpi">
          <span>Recovery plan</span>
          <strong>{approved ? POLICY_LABEL[approved.policy] : "Not approved"}</strong>
        </div>
        <div className="rc-kpi" title={utilization?.note}>
          <span>Technician utilization</span>
          <strong>{wait(utilization?.tech) ? <Bar w="60%" h={22} /> : pct(utilization?.tech)}</strong>
        </div>
        <div className="rc-kpi" title={utilization?.note}>
          <span>Bay utilization</span>
          <strong>{wait(utilization?.bay) ? <Bar w="60%" h={22} /> : pct(utilization?.bay)}</strong>
        </div>
      </div>

      <div className="ct-sub">
        <div className="ct-sub-head">
          <Clock3 size={14} aria-hidden="true" />
          <strong>Recovery history</strong>
          <span className="rc-muted">every approved plan and replan today</span>
        </div>
        <RecoveryHistory history={s.history} />
      </div>

      <div className="rc-source ct-live">
        <Radio size={14} aria-hidden="true" />
        <span>{live ? `${live} live order${live > 1 ? "s" : ""} from the simulator today` : "No live orders for this dealer yet"}</span>
        {s.events.length > 0 && (
          <>
            <span className="rc-dot" />
            <span className="rc-muted today-latest" title={s.events[s.events.length - 1]}>
              Latest: {s.events[s.events.length - 1]}
            </span>
          </>
        )}
      </div>
    </section>
  );
}

export default TodayPanel;
