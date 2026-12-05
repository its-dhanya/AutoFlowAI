import type { KpiSnapshot } from "../../types/scheduling";
import { count, duration, rupees } from "../../utils/ops";

type Row = {
  label: string;
  hint: string;
  before: number | null;
  after: number | null;
  fmt: (v: number | null) => string;
  /** Which way is an improvement. */
  better: "lower" | "higher";
  /** A cost of getting the result rather than an outcome: shown, not judged. */
  neutral?: boolean;
};

const pct = (v: number | null) => (v === null ? "—" : `${v}%`);
const ms = (v: number | null) => (v === null ? "—" : v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(1)} s`);

const perJob = (k: KpiSnapshot) => (k.scheduled ? Math.round(k.sourcing_cost / k.scheduled) : null);

function rows(b: KpiSnapshot, a: KpiSnapshot): Row[] {
  return [
    { label: "Jobs scheduled today", hint: "of all repair orders", before: b.scheduled, after: a.scheduled, fmt: count, better: "higher" },
    { label: "On-time completions", hint: "finish by the promised time", before: b.on_time, after: a.on_time, fmt: count, better: "higher" },
    { label: "Late jobs", hint: "finish after the promised time", before: b.late_orders, after: a.late_orders, fmt: count, better: "lower" },
    { label: "Weighted lateness", hint: "late minutes × urgency weight (1 / 3 / 6)", before: b.weighted_lateness, after: a.weighted_lateness, fmt: count, better: "lower" },
    { label: "Parts waiting time", hint: "car arrives → parts arrive, over blocked jobs that get parts (the baseline leaves some with none)", before: b.avg_parts_wait_min, after: a.avg_parts_wait_min, fmt: duration, better: "lower" },
    { label: "Repair turnaround", hint: "average finish time after opening", before: b.avg_turnaround_min, after: a.avg_turnaround_min, fmt: duration, better: "lower" },
    { label: "Technician utilization", hint: "assigned work ÷ available shift time", before: b.tech_utilization_pct, after: a.tech_utilization_pct, fmt: pct, better: "higher" },
    { label: "Bay utilization", hint: "occupied time ÷ available bay time", before: b.bay_utilization_pct, after: a.bay_utilization_pct, fmt: pct, better: "higher" },
    { label: "Sourcing cost per scheduled job", hint: "parts + transfer fees ÷ jobs scheduled (fair across different job counts)", before: perJob(b), after: perJob(a), fmt: rupees, better: "lower" },
    { label: "Total sourcing spend", hint: "parts + transfer fees selected; higher because more blocked jobs get parts", before: b.sourcing_cost, after: a.sourcing_cost, fmt: rupees, better: "lower", neutral: true },
  ];
}

function change(r: Row): { text: string; tone: "good" | "bad" | "flat" } {
  if (r.before === null || r.after === null) return { text: "—", tone: "flat" };
  const d = r.after - r.before;
  if (Math.abs(d) < 0.05) return { text: "no change", tone: "flat" };
  const good = (d < 0) === (r.better === "lower");
  const sign = d > 0 ? "+" : "−";
  const size = r.fmt === pct ? `${Math.abs(d).toFixed(1)} pts` : r.fmt(Math.abs(d));
  if (r.neutral) return { text: `${sign}${size}`, tone: "flat" };
  const rel = r.before ? ` (${d > 0 ? "+" : "−"}${Math.abs(Math.round((d / r.before) * 100))}%)` : "";
  return { text: `${sign}${size}${rel}`, tone: good ? "good" : "bad" };
}

/** Baseline vs recovery plan, every figure computed from this day's simulation. */
function BeforeAfter({ baseline, plan, planLabel }: { baseline: KpiSnapshot; plan: KpiSnapshot; planLabel: string }) {
  return (
    <div className="ba">
      <table className="rc-table">
        <thead>
          <tr>
            <th>Metric</th>
            <th>Without AutoFlow</th>
            <th>{planLabel}</th>
            <th>Change</th>
          </tr>
        </thead>
        <tbody>
          {rows(baseline, plan).map((r) => {
            const c = change(r);
            return (
              <tr key={r.label}>
                <td>
                  <strong>{r.label}</strong>
                  <div className="rc-muted ba-hint">{r.hint}</div>
                </td>
                <td>{r.fmt(r.before)}</td>
                <td><strong>{r.fmt(r.after)}</strong></td>
                <td className={`ba-${c.tone}`}>{c.text}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="rc-muted ba-note">
        Simulated results for this day’s data: the baseline calls dealers in directory order and schedules first come,
        first served, so it leaves blocked jobs unscheduled. Nothing here is a forecast; the percentages are calculated
        from the two runs. Plan generated in {ms(plan.recovery_time_ms)}.
      </p>
    </div>
  );
}

export default BeforeAfter;
