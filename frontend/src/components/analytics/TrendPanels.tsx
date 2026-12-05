import { CalendarClock, Info, LoaderCircle, TrendingUp } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../../services/api";
import type { TrendsResponse } from "../../types/dashboard";

const TYPE_LABEL: Record<string, string> = {
  tech_absent: "Technician absent",
  bay_down: "Bay out of service",
  part_delayed: "Part shipment delayed",
};

type State =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "success"; data: TrendsResponse };

const shortDate = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** Day-by-day completion outcomes and disruption breakdown (GET /api/analytics/trends). */
function TrendPanels({ dealerId }: { dealerId: string }) {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    api
      .getTrends(dealerId, 30, controller.signal)
      .then((data) => !controller.signal.aborted && setState({ status: "success", data }))
      .catch((e: unknown) => {
        if (!controller.signal.aborted) {
          setState({ status: "error", message: e instanceof Error ? e.message : "Trends could not be loaded." });
        }
      });
    return () => controller.abort();
  }, [dealerId]);

  if (state.status !== "success") {
    const body =
      state.status === "loading" ? (
        <p className="rc-muted"><LoaderCircle className="dashboard-spinner" size={14} /> Loading trends…</p>
      ) : (
        <p className="rc-bad-text"><Info size={14} /> {state.message}</p>
      );
    return (
      <>
        <section className="analytics-panel"><h2>Order completion trend</h2>{body}</section>
        <section className="analytics-panel"><h2>Disruptions</h2>{body}</section>
      </>
    );
  }

  const { history, disruptions } = state.data;
  const peak = Math.max(1, ...history.map((d) => d.orders));
  const rates = history.map((d) => d.on_time_rate_pct ?? 0);
  const avgRate = rates.length ? rates.reduce((a, b) => a + b, 0) / rates.length : 0;
  const worst = history.reduce((w, d) => ((d.on_time_rate_pct ?? 100) < (w?.on_time_rate_pct ?? 100) ? d : w), history[0]);
  const types = disruptions.by_type.reduce<Record<string, { upcoming: number; history: number; minutes: number }>>(
    (acc, r) => {
      const t = (acc[r.type] ??= { upcoming: 0, history: 0, minutes: 0 });
      t[r.period === "upcoming" ? "upcoming" : "history"] += r.count;
      t.minutes += r.minutes;
      return acc;
    },
    {},
  );
  const typePeak = Math.max(1, ...Object.values(types).map((t) => t.upcoming + t.history));
  const causePeak = Math.max(1, ...disruptions.by_cause.map((c) => c.count));

  return (
    <>
      <section className="analytics-panel" aria-labelledby="completion-title">
        <div className="analytics-panel-heading">
          <div>
            <span className="analytics-panel-eyebrow">LAST {history.length} DAYS</span>
            <h2 id="completion-title">Order completion trend</h2>
          </div>
          <TrendingUp size={18} aria-hidden="true" />
        </div>
        {history.length === 0 ? (
          <p className="rc-muted">No historical orders for this dealer.</p>
        ) : (
          <>
            <div className="trend-chart" role="img" aria-label="Orders per day, on time and late">
              {history.map((d) => (
                <div
                  className="trend-col"
                  key={d.date}
                  title={`${d.date}: ${d.orders} orders · ${d.late} late · ${d.on_time_rate_pct ?? "–"}% on time`}
                >
                  <span className="trend-late" style={{ height: `${(d.late / peak) * 100}%` }} />
                  <span className="trend-ok" style={{ height: `${(d.on_time / peak) * 100}%` }} />
                </div>
              ))}
            </div>
            <div className="trend-axis">
              <span>{shortDate(history[0].date)}</span>
              <span>{shortDate(history[history.length - 1].date)}</span>
            </div>
            <div className="gantt-legend">
              <span><i className="trend-ok" /> On time</span>
              <span><i className="trend-late" /> Late</span>
            </div>
            <p className="rc-muted">
              Average {avgRate.toFixed(1)}% on time per day
              {worst ? ` · worst day ${shortDate(worst.date)} (${worst.on_time_rate_pct}%, ${worst.late} late)` : ""}.
            </p>
          </>
        )}
      </section>

      <section className="analytics-panel" aria-labelledby="disruptions-title">
        <div className="analytics-panel-heading">
          <div>
            <span className="analytics-panel-eyebrow">HISTORY + UPCOMING</span>
            <h2 id="disruptions-title">Disruptions by type and cause</h2>
          </div>
          <CalendarClock size={18} aria-hidden="true" />
        </div>
        {Object.keys(types).length === 0 ? (
          <p className="rc-muted">No disruptions recorded for this dealer.</p>
        ) : (
          <>
            <div className="hbar-list">
              {Object.entries(types).map(([t, v]) => (
                <div className="hbar-row" key={t} title={`${v.history} past · ${v.upcoming} upcoming · ${v.minutes} min in total`}>
                  <span>{TYPE_LABEL[t] ?? t} <span className="rc-sub">{v.upcoming} upcoming</span></span>
                  <span className="hbar-track">
                    <span className="hbar-fill" style={{ width: `${((v.upcoming + v.history) / typePeak) * 100}%` }} />
                  </span>
                  <strong>{v.upcoming + v.history}</strong>
                </div>
              ))}
            </div>
            <h3 className="rc-muted" style={{ margin: "16px 0 8px" }}>Most common causes</h3>
            <div className="hbar-list">
              {disruptions.by_cause.map((c) => (
                <div className="hbar-row" key={c.cause}>
                  <span>{c.cause}</span>
                  <span className="hbar-track">
                    <span className="hbar-fill" style={{ width: `${(c.count / causePeak) * 100}%`, background: "#e0a03a" }} />
                  </span>
                  <strong>{c.count}</strong>
                </div>
              ))}
            </div>
          </>
        )}
      </section>
    </>
  );
}

export default TrendPanels;
