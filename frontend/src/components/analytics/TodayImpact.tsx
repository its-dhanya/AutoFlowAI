import { ArrowRight } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import type { RecoveryPlanResponse } from "../../types/recovery";
import type { KpiSnapshot } from "../../types/scheduling";
import { POLICY_LABEL, duration, rupees } from "../../utils/ops";
import BeforeAfter from "../recovery/BeforeAfter";
import { Bar } from "../ui/Loading";

const perJob = (k: KpiSnapshot) => (k.scheduled ? Math.round(k.sourcing_cost / k.scheduled) : 0);
const rate = (n: number, d: number) => (d ? Math.round((n / d) * 100) : 0);

type Props = { historicalOnTimePct?: number | null };

function Headline({ label, from, to, note, tone }: { label: string; from: string; to: string; note: string; tone: "good" | "flat" | "bad" }) {
  return (
    <div className={`imp-card imp-${tone}`}>
      <span className="imp-label">{label}</span>
      <div className="imp-nums"><s>{from}</s><ArrowRight size={18} aria-hidden="true" /><strong>{to}</strong></div>
      <span className="imp-note">{note}</span>
    </div>
  );
}

function Pair({ label, b, a, max, fmt }: { label: string; b: number; a: number; max: number; fmt: (v: number) => string }) {
  return (
    <div className="imp-pair">
      <span className="imp-pair-label">{label}</span>
      <div className="imp-bars">
        <div className="imp-bar-row"><span className="imp-bar imp-bar-base" style={{ width: `${(b / max) * 100}%` }} /><em>{fmt(b)}</em></div>
        <div className="imp-bar-row"><span className="imp-bar imp-bar-plan" style={{ width: `${(a / max) * 100}%` }} /><em>{fmt(a)}</em></div>
      </div>
    </div>
  );
}

/** The result in everyday terms. Every number is the difference between two simulated runs of today's floor. */
function PlainSummary({ b, a, rsPerPoint }: { b: KpiSnapshot; a: KpiSnapshot; rsPerPoint?: number }) {
  const items: { big: string; text: string }[] = [];
  const onTime = a.on_time - b.on_time;
  if (onTime > 0) items.push({ big: `+${onTime}`, text: "more cars finished on time today" });
  const faster = b.avg_turnaround_min != null && a.avg_turnaround_min != null ? Math.round(b.avg_turnaround_min - a.avg_turnaround_min) : 0;
  if (faster > 0) items.push({ big: duration(faster), text: "sooner out the door per car, on average" });
  const latePts = b.weighted_lateness - a.weighted_lateness;
  if (rsPerPoint && latePts > 0) items.push({ big: rupees(Math.round(latePts * rsPerPoint)), text: "of lateness cost avoided" });
  const techPts = Math.round(a.tech_utilization_pct - b.tech_utilization_pct);
  if (techPts > 0) items.push({ big: `+${techPts} pts`, text: "more technician time put to work" });
  if (!items.length) return null;
  return (
    <div className="imp-plain" aria-label="Result in plain terms">
      {items.map((i) => (
        <div key={i.text}><strong>{i.big}</strong><span>{i.text}</span></div>
      ))}
      <small>Simulated: today’s floor planned with and without AutoFlow. Not a forecast.</small>
    </div>
  );
}

/** Today's results: the recovery plan against doing nothing smart. Needs a plan, which takes a moment on first load. */
function TodayImpact({ historicalOnTimePct }: Props) {
  const [plans, setPlans] = useState<RecoveryPlanResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    api.planRecovery().then((p) => live && setPlans(p)).catch(() => live && setFailed(true));
    return () => { live = false; };
  }, []);

  const head = (
    <div className="impact-head">
      <div>
        <span className="page-eyebrow">TODAY’S IMPACT</span>
        <h2>Before and after AutoFlow</h2>
      </div>
      <Link className="today-link" to="/recovery-center">Open Recovery Center</Link>
    </div>
  );

  if (!plans) {
    return (
      <section className="dashboard-panel impact">
        {head}
        {failed ? (
          <p className="rc-muted">Couldn’t build today’s plan. Open the Recovery Center to see why.</p>
        ) : (
          <div className="sk-block sk-plain" role="status" aria-label="Building today’s comparison">
            <div className="imp-cards">{[0, 1, 2].map((i) => <div key={i} className="sk-card"><Bar w="45%" h={13} /><Bar w="70%" h={30} /><Bar w="85%" h={12} /></div>)}</div>
            <Bar h={120} />
            <span className="sk-label">Building today’s comparison…</span>
          </div>
        )}
      </section>
    );
  }

  const b = plans.baseline.kpis;
  const a = plans.plans.balanced.kpis;
  const more = a.scheduled - b.scheduled;
  const cb = perJob(b), ca = perJob(a);
  const costPct = cb ? Math.round(((ca - cb) / cb) * 100) : 0;
  const lateSame = a.late_orders === b.late_orders;
  const todayOnTime = rate(a.on_time, a.scheduled);
  const uMax = Math.max(100, a.tech_utilization_pct ?? 0, b.tech_utilization_pct ?? 0, a.bay_utilization_pct ?? 0, b.bay_utilization_pct ?? 0);
  const jMax = Math.max(1, a.scheduled, b.scheduled);

  const why: string[] = [];
  if (more > 0) why.push(`${more} more job${more > 1 ? "s" : ""} get scheduled because blocked jobs get their parts sourced instead of waiting.`);
  if (cb && ca) why.push(`Parts cost per scheduled job is ${rupees(ca)} against ${rupees(cb)} (${costPct <= 0 ? "" : "+"}${costPct}%): AutoFlow buys for more jobs, so the total spend rises but each job costs ${costPct <= 0 ? "less" : "more"}.`);
  why.push(
    lateSame
      ? `Late jobs hold at ${a.late_orders}: the extra jobs run without adding lateness.`
      : a.late_orders < b.late_orders
      ? `Late jobs fall from ${b.late_orders} to ${a.late_orders}: sourcing parts early lets jobs start on time.`
      : `Late jobs rise from ${b.late_orders} to ${a.late_orders} because the plan schedules more jobs, so more of them can run past their promised time.`,
  );
  if (historicalOnTimePct != null) why.push(`${todayOnTime}% of today’s scheduled jobs finish on time, against ${historicalOnTimePct}% across history.`);

  return (
    <section className="dashboard-panel impact">
      {head}

      <PlainSummary b={b} a={a} rsPerPoint={plans.plans.balanced.sourcing_decision?.rs_per_weighted_late_min} />

      <div className="imp-cards">
        <Headline label="Jobs scheduled" from={String(b.scheduled)} to={String(a.scheduled)} tone={more > 0 ? "good" : more < 0 ? "bad" : "flat"}
          note={more === 0 ? "No change" : `${more > 0 ? "+" : "−"}${Math.abs(more)} job${Math.abs(more) === 1 ? "" : "s"} (${b.scheduled ? `${more > 0 ? "+" : "−"}${Math.abs(Math.round((more / b.scheduled) * 100))}%` : "n/a"})`} />
        <Headline label="Parts cost per job" from={rupees(cb)} to={rupees(ca)} tone={costPct < 0 ? "good" : costPct > 0 ? "bad" : "flat"}
          note={costPct === 0 ? "No change" : `${costPct < 0 ? "−" : "+"}${Math.abs(costPct)}% per scheduled job`} />
        <Headline label="Late jobs" from={String(b.late_orders)} to={String(a.late_orders)} tone={a.late_orders < b.late_orders ? "good" : a.late_orders > b.late_orders ? "bad" : "flat"}
          note={a.late_orders === b.late_orders ? "Unchanged" : `${a.late_orders < b.late_orders ? "−" : "+"}${Math.abs(a.late_orders - b.late_orders)} job${Math.abs(a.late_orders - b.late_orders) === 1 ? "" : "s"}`} />
      </div>

      <div className="imp-chart">
        <div className="imp-legend"><span><i className="imp-bar-base" /> Without AutoFlow</span><span><i className="imp-bar-plan" /> {POLICY_LABEL.balanced}</span></div>
        <Pair label="Jobs scheduled" b={b.scheduled} a={a.scheduled} max={jMax} fmt={(v) => String(v)} />
        <Pair label="On-time jobs" b={b.on_time} a={a.on_time} max={jMax} fmt={(v) => String(v)} />
        <Pair label="Technician utilization" b={b.tech_utilization_pct ?? 0} a={a.tech_utilization_pct ?? 0} max={uMax} fmt={(v) => `${Math.round(v)}%`} />
        <Pair label="Bay utilization" b={b.bay_utilization_pct ?? 0} a={a.bay_utilization_pct ?? 0} max={uMax} fmt={(v) => `${Math.round(v)}%`} />
      </div>

      <ul className="imp-why">{why.map((w) => <li key={w}>{w}</li>)}</ul>

      <details className="imp-more">
        <summary>See every metric</summary>
        <BeforeAfter baseline={b} plan={a} planLabel={POLICY_LABEL.balanced} />
      </details>
    </section>
  );
}

export default TodayImpact;
