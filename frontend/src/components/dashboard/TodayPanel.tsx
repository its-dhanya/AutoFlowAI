import { CircleAlert, LoaderCircle, Radio } from "lucide-react";
import { Link } from "react-router-dom";
import { useState } from "react";
import { useOperationsState } from "../../hooks/useOperationsState";
import { api } from "../../services/api";
import RecoveryHistory from "../recovery/RecoveryHistory";
import { POLICY_LABEL, count } from "../../utils/ops";

/** Today's floor at the home dealer, from the recovery planner (polled, so live orders show up). */
function TodayPanel({ dealerId }: { dealerId?: string }) {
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
          <p className="rc-muted">
            <LoaderCircle className="dashboard-spinner" size={14} /> Loading today’s floor…
          </p>
        )}
      </section>
    );
  }

  const live = s.ros.filter((r) => r.live).length;
  const approved = s.approved;
  const k = s.kpis;
  const src = s.source;

  return (
    <section className="dashboard-panel" aria-labelledby="today-heading">
      <div className="dashboard-panel-heading">
        <div>
          <span className="dashboard-panel-eyebrow">
            TODAY · {src?.dealer ?? s.home}
            {src?.date ? ` · ${src.date}` : ""}
            {src ? ` · ${src.source === "db" ? "CLOUD SQL" : src.source === "dataset" ? "DATASET CSVs" : "DEMO"}` : ""}
          </span>
          <h2 id="today-heading">Today’s floor</h2>
        </div>
        <Link className="today-link" to="/recovery-center">
          Open Recovery Center →
        </Link>
      </div>

      {s.replan_needed && (
        <div className="rc-alert" role="alert" style={{ marginBottom: 12 }}>
          <CircleAlert size={16} aria-hidden="true" />
          <div>New orders arrived after the plan was approved. Replan in the Recovery Center.</div>
        </div>
      )}

      <div className="today-grid">
        <div className="rc-kpi">
          <span>Repair orders today</span>
          <strong>{count(s.ros.length)}</strong>
        </div>
        <div className={`rc-kpi ${approved ? "rc-kpi-good" : s.shortages.blocked.length ? "rc-kpi-bad" : ""}`}>
          <span>Waiting on parts</span>
          <strong>
            {approved ? "0 (sourced)" : count(s.shortages.blocked.length)}
          </strong>
        </div>
        <div className="rc-kpi">
          <span>Recovery plan</span>
          <strong>{approved ? POLICY_LABEL[approved.policy] : "Not approved yet"}</strong>
        </div>
        <div className={`rc-kpi ${k.late_orders ? "rc-kpi-bad" : "rc-kpi-good"}`}>
          <span>{approved ? "Late jobs (plan)" : "Late jobs (before recovery)"}</span>
          <strong>
            {count(k.late_orders)} · {k.scheduled}/{k.repair_orders} scheduled
          </strong>
        </div>
      </div>

      {s.history.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <span className="dashboard-panel-eyebrow">RECOVERY HISTORY</span>
          <RecoveryHistory history={s.history} />
        </div>
      )}

      <div className="rc-source" style={{ marginTop: 12 }}>
        <Radio size={14} aria-hidden="true" />
        <span>
          {live ? `${live} live order${live > 1 ? "s" : ""} from the simulator today` : "No live orders for this dealer yet"}
        </span>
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
