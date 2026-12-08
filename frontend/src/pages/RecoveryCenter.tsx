import {
  AlertTriangle,
  BadgeCheck,
  CircleAlert,
  Database,
  LoaderCircle,
  RefreshCw,
  Route,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import { useMemo, useState } from "react";
import BeforeAfter from "../components/recovery/BeforeAfter";
import RecoveryHistory from "../components/recovery/RecoveryHistory";
import PriceSensitivity from "../components/recovery/PriceSensitivity";
import PartsNetwork from "../components/recovery/PartsNetwork";
import WhyChoice from "../components/recovery/WhyChoice";
import { askAssistant } from "../components/assistant/ask";
import ScheduleGantt from "../components/recovery/ScheduleGantt";
import { useOperationsState } from "../hooks/useOperationsState";
import { api } from "../services/api";
import type { DisruptionKind } from "../types/api";
import type { DashboardState } from "../types/dashboard";
import type {
  DisruptionResponse,
  RecoveryPlanResponse,
  RecoveryPolicy,
  RecoveryPolicyPlan,
  SourcingResult,
  SourcingTuple,
} from "../types/recovery";
import type { KpiSnapshot } from "../types/scheduling";
import {
  POLICY_BLURB,
  POLICY_LABEL,
  clock,
  count,
  duration,
  errorText,
  rupees,
} from "../utils/ops";
import { Bar, LoadingBars } from "../components/ui/Loading";

const POLICIES: RecoveryPolicy[] = ["balanced", "fastest", "cheapest"];

type View = "shortages" | "plans" | "schedule";

type Busy = null | "plan" | "approve" | "disrupt" | "approve-replan" | "dismiss-replan" | "reset";

function sourceLabel(s: DashboardState["source"]): string {
  if (!s) return "Recovery data";
  const name =
    s.source === "db" ? "Cloud SQL" : s.source === "dataset" ? "Dataset CSVs" : "Demo day";
  return `${name} · ${s.dealer}${s.date ? ` · ${s.date}` : ""}`;
}

function Kpi({ label, value, tone }: { label: string; value: string; tone?: "good" | "bad" }) {
  return (
    <div className={`rc-kpi ${tone ? `rc-kpi-${tone}` : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function planKpis(k: KpiSnapshot) {
  return [
    { label: "Scheduled today", value: `${k.scheduled} / ${k.repair_orders}` },
    { label: "Late jobs", value: count(k.late_orders), tone: k.late_orders ? "bad" : "good" },
    { label: "Weighted lateness", value: count(k.weighted_lateness) },
    { label: "Parts + transfer", value: rupees(k.sourcing_cost) },
  ] as const;
}

function SourcingTable({ results }: { results: SourcingResult[] }) {
  if (!results.length) {
    return <p className="rc-muted">No parts are short: every job can use local stock.</p>;
  }
  return (
    <div className="rc-table-scroll">
      <table className="rc-table">
        <thead>
          <tr>
            <th>Part needed</th>
            <th>Source</th>
            <th>Qty</th>
            <th>Arrives</th>
            <th>Cost</th>
            <th>Reliability</th>
          </tr>
        </thead>
        <tbody>
          {results.flatMap((r) =>
            r.feasible
              ? r.lines.map((l, i) => (
                  <tr key={`${r.part}-${l.dealer}-${l.part}-${i}`}>
                    <td>{i === 0 ? <strong>{r.part}</strong> : null}</td>
                    <td>
                      {l.dealer} · {l.dealer_name}
                      {l.part !== r.part && <span className="rc-tag">alt {l.part}</span>}
                    </td>
                    <td>{l.qty}</td>
                    <td>
                      {clock(l.eta)}
                      {l.delay ? <span className="rc-tag rc-tag-bad">+{l.delay} min delay</span> : null}
                    </td>
                    <td>{rupees(l.qty * l.unit_price + l.fee)}</td>
                    <td>{Math.round(l.rel * 100)}%</td>
                  </tr>
                ))
              : [
                  <tr key={r.part}>
                    <td><strong>{r.part}</strong></td>
                    <td colSpan={5} className="rc-bad-text">{r.reason}</td>
                  </tr>,
                ],
          )}
        </tbody>
      </table>
    </div>
  );
}

function DecisionNote({ plan }: { plan: RecoveryPolicyPlan }) {
  const d = plan.sourcing_decision;
  if (!d) return null;
  const rows = [
    ["This plan", d.chosen],
    ...(["fastest", "cheapest"] as const)
      .filter((p) => d.versus[p])
      .map((p) => [p === "fastest" ? "Fastest sources" : "Cheapest sources", d.versus[p]!] as const),
  ] as const;
  return (
    <div className="rc-decision">
      <div className="rc-decision-head">
        <Sparkles size={15} aria-hidden="true" />
        Schedule-aware sourcing · {d.options_evaluated} source mixes tried
        {d.search === "exhaustive" ? " (all of them)" : ""}, the best ones fully scheduled
      </div>
      <table className="rc-table rc-table-compact">
        <thead>
          <tr><th /><th>Parts + fees</th><th>Lateness cost</th><th>Total</th></tr>
        </thead>
        <tbody>
          {rows.map(([name, c]) => (
            <tr key={name}>
              <td>{name}</td>
              <td>{rupees(c.parts_rs)}</td>
              <td>
                {rupees(c.lateness_rs)}
                {!!c.deferred && <span className="rc-muted"> · {c.deferred} not scheduled today</span>}
              </td>
              <td><strong>{rupees(c.total_rs)}</strong></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="rc-muted">
        Finishing more cars today comes first; among equal options, lateness is priced at ₹{d.rs_per_weighted_late_min} per minute × urgency weight (1 / 3 / 6).
      </p>
      <PriceSensitivity decision={d} />
    </div>
  );
}

function RecoveryCenter() {
  const { state, refresh } = useOperationsState(8000);
  const [plans, setPlans] = useState<RecoveryPlanResponse | null>(null);
  const [selected, setSelected] = useState<RecoveryPolicy>("balanced");
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState<string | null>(null);
  const [persistenceNotice, setPersistenceNotice] = useState<string | null>(null);
  const [disruption, setDisruption] = useState<DisruptionResponse | null>(null);
  const [chosenView, setView] = useState<View | null>(null);
  // While a replan is pending the backend releases the approved plan; keep it here for the before/after view.
  const [before, setBefore] = useState<NonNullable<DashboardState["approved"]> | null>(null);
  const [kind, setKind] = useState<DisruptionKind>("transfer_delay");
  const [line, setLine] = useState<string>("");
  const [minutes, setMinutes] = useState(180);
  const [tech, setTech] = useState<string>("");
  const [from, setFrom] = useState(120);

  const s = state.data;
  const approved = s?.approved ?? (disruption ? before : null);
  const approvedLines = useMemo(
    () =>
      [...new Set((approved?.sourcing ?? []).flatMap((r) =>
        r.feasible ? r.lines.map((l) => `${l.dealer}|${l.part}`) : [],
      ))],
    [approved],
  );
  const highlight = useMemo(
    () => new Set(disruption?.affected_ros ?? []),
    [disruption],
  );

  const run = async (what: Busy, fn: () => Promise<void>) => {
    setBusy(what);
    setError(null);
    setPersistenceNotice(null);
    try {
      await fn();
      await refresh();
    } catch (e: unknown) {
      setError(errorText(e, "The request failed."));
    } finally {
      setBusy(null);
    }
  };

  const generate = () =>
    run("plan", async () => {
      setDisruption(null);
      setView("plans");
      window.scrollTo({ top: 0, behavior: "smooth" });
      setPlans(await api.planRecovery());
    });
  const approve = () =>
    run("approve", async () => {
      const result = await api.approveRecovery({ policy: selected });
      if (result.durability === "volatile") {
        setPersistenceNotice("This approval is only in memory and will be lost if the backend restarts.");
      }
      setPlans(null);
      setView("schedule");
    });
  const disrupt = () =>
    run("disrupt", async () => {
      const [dealer, part] = (line || approvedLines[0] || "|").split("|");
      setBefore(approved);
      setDisruption(
        await api.createDisruption(
          kind === "technician_absent"
            ? { kind, tech: tech || null, from_: from }
            : { kind, dealer: dealer || null, part: part || null, minutes },
        ),
      );
    });
  const quickDelay = () =>
    run("disrupt", async () => {
      const [dealer, part] = (approvedLines[0] || "|").split("|");
      setKind("transfer_delay");
      setMinutes(120);
      setLine(approvedLines[0] ?? "");
      setBefore(approved);
      setDisruption(await api.createDisruption({ kind: "transfer_delay", dealer: dealer || null, part: part || null, minutes: 120 }));
    });
  const approveReplan = () =>
    run("approve-replan", async () => {
      const result = await api.approveDisruption();
      if (result.durability === "volatile") {
        setPersistenceNotice("This approval is only in memory and will be lost if the backend restarts.");
      }
      setDisruption(null);
    });
  const dismissReplan = () =>
    run("dismiss-replan", async () => {
      await api.dismissDisruption();
      setDisruption(null);
      setBefore(null);
    });
  const reset = (dealer?: string) =>
    run("reset", async () => {
      await api.reset(dealer);
      setPlans(null);
      setDisruption(null);
      setView(null);
    });

  if (!s) {
    return (
      <section className="dashboard-state" role={state.status === "error" ? "alert" : "status"}>
        {state.status === "error" ? (
          <>
            <AlertTriangle size={22} aria-hidden="true" />
            <div>
              <h2>Recovery data is unavailable</h2>
              <p>{state.status === "error" ? state.message : ""}</p>
            </div>
          </>
        ) : (
          <>
            <LoadingBars label="Loading today’s floor…" rows={6} />
          </>
        )}
      </section>
    );
  }

  const shortages = s.shortages.groups;
  const view: View = chosenView ?? (approved && !plans ? "schedule" : plans ? "plans" : "shortages");
  const tabs: { id: View; label: string; hint: string }[] = [
    { id: "shortages", label: "Shortages", hint: `${s.shortages.blocked.length} blocked` },
    { id: "plans", label: "Compare & approve", hint: plans ? "3 plans ready" : "not generated" },
    { id: "schedule", label: "Schedule & replan", hint: approved ? "plan approved" : "before recovery" },
  ];
  const current = plans?.plans[selected];
  const deferred = Object.entries(s.schedule).filter(([, e]) => e.deferred);
  const byId = new Map(s.ros.map((r) => [r.id, r]));

  return (
    <div className="rc-page">
      <div className="rc-topbar">
        <div className="rc-source">
          <Database size={15} aria-hidden="true" />
          <span>{sourceLabel(s.source)}</span>
          <span className="rc-dot" />
          <span>{count(s.ros.length)} repair orders</span>
          <span className="rc-dot" />
          <span>{count(s.shortages.blocked.length)} waiting on parts</span>
          {s.source?.fallback_reason && (
            <span className="rc-tag rc-tag-bad" title={s.source.fallback_reason}>DB fallback</span>
          )}
        </div>
        <label className="rc-dealer">
          Dealer
          <select
            value={s.source?.dealer ?? s.home}
            disabled={busy !== null}
            onChange={(e) => {
              if (
                !s.approved ||
                window.confirm(`Switch to ${e.target.value}? Saved plans are preserved; volatile in-memory plans may be lost.`)
              )
                reset(e.target.value);
            }}
          >
            {Object.entries(s.dealers)
              .filter(([id]) => id.startsWith("D"))
              .map(([id]) => (
                <option key={id} value={id}>{id}</option>
              ))}
          </select>
        </label>
        <button className="dashboard-button" type="button" onClick={() => reset()} disabled={busy !== null}>
          {busy === "reset" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <RefreshCw size={15} />}
          Reset day
        </button>
      </div>

      <div className="rc-tabs" role="tablist" aria-label="Recovery stages">
        {tabs.map((t, i) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={view === t.id}
            className={`rc-tab ${view === t.id ? "rc-tab-on" : ""}`}
            onClick={() => setView(t.id)}
          >
            <span className="rc-tab-n">{i + 1}</span>
            <span>
              <strong>{t.label}</strong>
              <small>{t.hint}</small>
            </span>
          </button>
        ))}
      </div>

      {s.replan_needed && (
        <section className="rc-alert" role="alert">
          <CircleAlert size={18} aria-hidden="true" />
          <div>
            <strong>New repair orders arrived after this plan was approved.</strong>
            <span> They are on the floor but not on the schedule. Generate a new recovery plan.</span>
          </div>
          <button className="rc-primary" type="button" onClick={generate} disabled={busy !== null}>
            {busy === "plan" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <RefreshCw size={15} />}
            {busy === "plan" ? "Replanning…" : "Replan now"}
          </button>
        </section>
      )}

      {s.pending && !disruption && (
        <section className="rc-alert" role="status">
          <CircleAlert size={18} aria-hidden="true" />
          <div>A replan is waiting for approval.</div>
          <button className="rc-primary" type="button" onClick={approveReplan} disabled={busy !== null}>
            Approve replan
          </button>
          <button className="rc-secondary" type="button" onClick={dismissReplan} disabled={busy !== null}>
            Dismiss
          </button>
        </section>
      )}

      {error && (
        <section className="rc-alert rc-alert-error" role="alert">
          <AlertTriangle size={18} aria-hidden="true" />
          <div>{error}</div>
        </section>
      )}

      {persistenceNotice && (
        <section className="rc-alert" role="status">
          <CircleAlert size={18} aria-hidden="true" />
          <div>{persistenceNotice}</div>
        </section>
      )}

      {view === "shortages" && (
      <section className="dashboard-panel" aria-labelledby="rc-short">
        <div className="dashboard-panel-heading">
          <div>
            <span className="dashboard-panel-eyebrow">SHORTAGES</span>
            <h2 id="rc-short">Parts short today</h2>
          </div>
          <div className="rc-head-actions">
            <span className="rc-muted">{shortages.length} parts · {s.shortages.blocked.length} jobs blocked</span>
            {shortages.length > 0 && (
              <button className="rc-primary" type="button" onClick={generate} disabled={busy !== null}>
                {busy === "plan" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <Zap size={15} />}
                {plans ? "Re-generate plans" : "Generate recovery plans"}
              </button>
            )}
          </div>
        </div>
        {shortages.length === 0 ? (
          <p className="rc-muted">No shortages: local stock covers every job today.</p>
        ) : (
          <div className="rc-table-scroll">
            <table className="rc-table">
              <thead>
                <tr><th>Part</th><th>Short</th><th>Severity</th><th>Blocked jobs</th><th>Why it matters</th></tr>
              </thead>
              <tbody>
                {shortages.map((g) => (
                  <tr key={g.part}>
                    <td>
                      <strong>{g.part}</strong>
                      <span className="rc-sub">{s.parts[g.part]?.name}</span>
                    </td>
                    <td>{g.short_qty}</td>
                    <td><span className={`rc-sev rc-sev-${g.severity}`}>{g.severity}</span></td>
                    <td>{g.ros.map((x) => x.ro).join(", ")}</td>
                    <td className="rc-muted">
                      urgency {g.max_urgency} · slack {duration(g.min_slack)}
                      {g.shared ? " · shared by several jobs" : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="rc-actions">
          <button className="rc-primary" type="button" onClick={generate} disabled={busy !== null}>
            {busy === "plan" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <Zap size={15} />}
            {plans ? "Re-generate plans" : "Generate recovery plans"}
          </button>
          {busy === "plan" && (
            <span className="rc-muted">
              Sourcing, scheduling and verifying three plans… about 20 seconds on a full day.
            </span>
          )}
        </div>
      </section>
      )}

      {view === "plans" && !plans && busy === "plan" && (
        <section className="dashboard-panel rc-working" role="status" aria-live="polite">
          <div className="rc-working-head">
            <LoaderCircle className="dashboard-spinner" size={20} aria-hidden="true" />
            <div>
              <h2>Building recovery plans…</h2>
              <p className="rc-muted">Sourcing parts, scheduling technicians and bays, then verifying every plan. About 20 seconds on a full day.</p>
            </div>
          </div>
          <div className="rc-progress"><span /></div>
          <div className="rc-working-cards">
            {[0, 1, 2].map((i) => <div key={i} className="sk-card"><Bar w="45%" h={16} /><Bar w="70%" h={28} /><Bar w="85%" /><Bar w="60%" /></div>)}
          </div>
        </section>
      )}

      {view === "plans" && !plans && busy !== "plan" && (
        <section className="dashboard-panel rc-empty">
          <Zap size={22} aria-hidden="true" />
          <h2>No plans generated yet</h2>
          <p className="rc-muted">
            {approved
              ? "A plan is already approved. Generate again to compare alternatives for today's floor."
              : "Generate three recovery plans (fastest, lowest cost, best trade-off) and compare them side by side."}
          </p>
          <button className="rc-primary" type="button" onClick={generate} disabled={busy !== null}>
            <Zap size={15} />
            Generate recovery plans
          </button>
        </section>
      )}

      {view === "plans" && plans && (
        <section className="dashboard-panel" aria-labelledby="rc-compare">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">COMPARE & APPROVE</span>
              <h2 id="rc-compare">Recovery plans</h2>
            </div>
          </div>
          <div className="rc-plan-grid">
            {POLICIES.map((p) => {
              const pl = plans.plans[p];
              return (
                <button
                  type="button"
                  key={p}
                  className={`rc-plan ${selected === p ? "rc-plan-selected" : ""}`}
                  onClick={() => setSelected(p)}
                  aria-pressed={selected === p}
                >
                  <div className="rc-plan-head">
                    <strong>{POLICY_LABEL[p]}</strong>
                    {p === "balanced" && <span className="rc-tag">recommended</span>}
                  </div>
                  <p>{POLICY_BLURB[p]}</p>
                  <div className="rc-kpis">
                    {planKpis(pl.kpis).map((k) => (
                      <Kpi key={k.label} label={k.label} value={k.value} tone={"tone" in k ? k.tone : undefined} />
                    ))}
                  </div>
                  <div className="rc-plan-foot">
                    {pl.verification?.verified ? (
                      <span className="rc-ok"><ShieldCheck size={13} /> Z3 verified · {pl.verification.rules_checked} rules</span>
                    ) : (
                      <span className="rc-bad-text"><AlertTriangle size={13} /> Not verified</span>
                    )}
                    {(pl.kpis.carried_over ?? 0) > 0 && (
                      <span className="rc-muted">{pl.kpis.carried_over} carried to tomorrow</span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="rc-baseline">
            <span>Without AutoFlow (call dealers in order, first come first served):</span>
            <strong>
              {plans.baseline.kpis.scheduled}/{plans.baseline.kpis.repair_orders} scheduled ·{" "}
              {plans.baseline.kpis.late_orders} late · weighted lateness{" "}
              {count(plans.baseline.kpis.weighted_lateness)}
            </strong>
          </div>

          {current && (
            <div className="rc-detail">
              <h3>Before and after: {POLICY_LABEL[selected]} vs without AutoFlow</h3>
              <BeforeAfter baseline={plans.baseline.kpis} plan={current.kpis} planLabel={POLICY_LABEL[selected]} />
            </div>
          )}

          {current && (
            <div className="rc-detail">
              <h3>{POLICY_LABEL[selected]}: where the parts come from</h3>
              <DecisionNote plan={current} />
              {current.sourcing.length === 0 ? (
                <p className="rc-muted">No parts are short: every job can use local stock.</p>
              ) : (
                <>
                  <PartsNetwork results={current.sourcing} home={s.home} />
                  <WhyChoice results={current.sourcing} />
                  <details className="ct-fold">
                    <summary>See the sourcing as a table</summary>
                    <SourcingTable results={current.sourcing} />
                  </details>
                </>
              )}
              {current.explanations.length > 0 && (
                <ul className="dashboard-notes">
                  {current.explanations.map((e, i) => <li key={`${i}-${e}`}>{e}</li>)}
                </ul>
              )}
              <div className="rc-actions">
                <button
                  className="rc-primary"
                  type="button"
                  onClick={approve}
                  disabled={busy !== null || !current.verification?.verified || current.violations.length > 0}
                >
                  {busy === "approve" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <BadgeCheck size={15} />}
                  Approve {POLICY_LABEL[selected]}
                </button>
                <span className="rc-muted">
                  Reserves the stock at the source dealers and commits this schedule.
                </span>
              </div>
            </div>
          )}
        </section>
      )}

      {view === "schedule" && (<>
      <section className="dashboard-panel" aria-labelledby="rc-schedule">
        <div className="dashboard-panel-heading">
          <div>
            <span className="dashboard-panel-eyebrow">
              {approved ? `APPROVED · ${POLICY_LABEL[approved.policy].toUpperCase()}` : "BEFORE RECOVERY"}
            </span>
            <h2 id="rc-schedule">Today’s schedule</h2>
          </div>
          <div className="rc-kpis rc-kpis-inline">
            <Kpi label="Scheduled" value={`${s.kpis.scheduled}/${s.kpis.repair_orders}`} />
            <Kpi label="On time" value={count(s.kpis.on_time)} tone="good" />
            <Kpi label="Late" value={count(s.kpis.late_orders)} tone={s.kpis.late_orders ? "bad" : undefined} />
            <Kpi label="Technicians busy" value={`${s.kpis.tech_utilization_pct}%`} />
          </div>
        </div>
        {!approved && (
          <p className="rc-muted">
            Jobs waiting on parts cannot be placed until a recovery plan is approved.
          </p>
        )}
        <ScheduleGantt
          schedule={disruption ? disruption.proposal.schedule : s.schedule}
          ros={s.ros}
          techs={s.techs}
          bays={s.bays}
          dayEnd={s.day_end}
          highlight={highlight}
        />
        {deferred.length > 0 && !disruption && (
          <div className="rc-deferred">
            <strong>Not on today’s schedule ({deferred.length})</strong>
            <ul>
              {deferred.map(([id, e]) => (
                <li key={id}>
                  <span className={e.reason === "carried_over" ? "rc-tag" : "rc-tag rc-tag-bad"}>
                    {e.label ?? (s.shortages.blocked.includes(id) ? "Waiting on parts" : "Not scheduled")}
                  </span>{" "}
                  {id} · {byId.get(id)?.job}{" "}
                  <button type="button" className="rc-why" onClick={() => askAssistant(`Why is ${id} not on today's schedule?`)}>Why?</button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>


      {approved && (
        <section className="dashboard-panel" aria-labelledby="rc-disrupt">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">MONITOR</span>
              <h2 id="rc-disrupt">Something went wrong? Replan</h2>
            </div>
            <Route size={18} aria-hidden="true" />
          </div>
          {!disruption && approvedLines.length > 0 && (
            <div className="rc-whatif">
              <div>
                <strong>Try it: what if a transfer runs 2 hours late?</strong>
                <span className="rc-muted">
                  AutoFlow re-sources, replans and shows exactly which jobs move.
                </span>
              </div>
              <button className="rc-primary" type="button" onClick={quickDelay} disabled={busy !== null}>
                {busy === "disrupt" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <Zap size={15} />}
                {busy === "disrupt" ? "Replanning…" : "Delay a transfer by 2 h"}
              </button>
            </div>
          )}
          <div className="rc-form">
            <label>
              What happened
              <select value={kind} onChange={(e) => setKind(e.target.value as DisruptionKind)}>
                <option value="transfer_delay">A transfer is delayed</option>
                <option value="part_unavailable">A source’s stock is unavailable</option>
                <option value="technician_absent">A technician has to leave</option>
              </select>
            </label>
            {kind === "technician_absent" ? (
              <>
                <label>
                  Technician
                  <select value={tech} onChange={(e) => setTech(e.target.value)}>
                    <option value="">Busiest technician</option>
                    {Object.entries(s.techs).map(([id, t]) => (
                      <option key={id} value={id}>{t.name} ({id})</option>
                    ))}
                  </select>
                </label>
                <label>
                  Leaves at
                  <select value={from} onChange={(e) => setFrom(Number(e.target.value))}>
                    {Array.from({ length: 10 }, (_, i) => i * 60).map((m) => (
                      <option key={m} value={m}>{clock(m)}</option>
                    ))}
                  </select>
                </label>
              </>
            ) : (
              <>
                <label>
                  Shipment
                  <select value={line} onChange={(e) => setLine(e.target.value)}>
                    {approvedLines.length === 0 && <option value="">No transfers in this plan</option>}
                    {approvedLines.map((l) => {
                      const [d, p] = l.split("|");
                      return <option key={l} value={l}>{p} from {d}</option>;
                    })}
                  </select>
                </label>
                {kind === "transfer_delay" && (
                  <label>
                    Delay
                    <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
                      {[60, 120, 180, 300].map((m) => <option key={m} value={m}>{duration(m)}</option>)}
                    </select>
                  </label>
                )}
              </>
            )}
            <button
              className="rc-primary"
              type="button"
              onClick={disrupt}
              disabled={busy !== null || (kind !== "technician_absent" && approvedLines.length === 0)}
            >
              {busy === "disrupt" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <Zap size={15} />}
              Replan
            </button>
          </div>

          {disruption && (
            <div className="rc-replan">
              <h3>{disruption.description}</h3>
              <div className="rc-kpis rc-kpis-inline">
                <Kpi label="Late jobs" value={`${approved.kpis.late_orders} → ${disruption.proposal.kpis.late_orders}`} />
                <Kpi label="Weighted lateness" value={`${count(approved.kpis.weighted_lateness)} → ${count(disruption.proposal.kpis.weighted_lateness)}`} />
                <Kpi label="Scheduled" value={`${approved.kpis.scheduled} → ${disruption.proposal.kpis.scheduled}`} />
                <Kpi label="Jobs moved" value={`${count(disruption.changes.filter((c) => Object.keys(c.diff).some((k) => k !== "bay")).length)}${disruption.changes.some((c) => Object.keys(c.diff).every((k) => k === "bay")) ? ` (+${disruption.changes.filter((c) => Object.keys(c.diff).every((k) => k === "bay")).length} bay swaps)` : ""}`} />
              </div>
              {(() => {
                const key = (l: SourcingTuple) => `${l[0]}|${l[1]}|${l[2]}|${l[3]}`;
                const was = new Set(disruption.previous_sourcing.map(key));
                const now = new Set(disruption.new_sourcing.map(key));
                const out = disruption.previous_sourcing.filter((l) => !now.has(key(l)));
                const into = disruption.new_sourcing.filter((l) => !was.has(key(l)));
                const fmt = (l: SourcingTuple) => `${l[2]} × ${l[1]} from ${l[0]} (arrives ${clock(l[3])})`;
                return (
                  <p className="rc-muted">
                    {out.length || into.length
                      ? `Sourcing changed: ${out.map(fmt).join("; ") || "nothing dropped"} → ${into.map(fmt).join("; ") || "nothing added"}.`
                      : "The same parts are sourced from the same places, only the arrival times moved."}
                    {disruption.changes.length === 0 && " No job is affected, so the schedule stays as it is."}
                  </p>
                );
              })()}
              {disruption.changes.length > 0 && (
                <div className="rc-table-scroll">
                  <table className="rc-table">
                    <thead><tr><th>Job</th><th>What changes</th><th>Lateness</th></tr></thead>
                    <tbody>
                      {disruption.changes.map((c) => (
                        <tr key={c.ro}>
                          <td><strong>{c.ro}</strong><span className="rc-sub">{byId.get(c.ro)?.job}</span></td>
                          <td>
                            {Object.entries(c.diff).map(([k, [a, b]]) => (
                              <div key={k}>
                                {k === "parts_ready" ? "parts ready" : k === "deferred" ? "today" : k === "tech" ? "technician" : k}:{" "}
                                {k === "start" || k === "parts_ready"
                                  ? `${clock(a as number)} → ${clock(b as number)}`
                                  : k === "deferred"
                                    ? `${a ? "carried over" : "scheduled"} → ${b ? "carried over" : "scheduled"}`
                                    : k === "tech"
                                      ? `${s.techs[String(a)]?.name ?? a ?? "—"} → ${s.techs[String(b)]?.name ?? b ?? "—"}`
                                      : k === "bay"
                                        ? `${s.bays[String(a)]?.name ?? a ?? "—"} → ${s.bays[String(b)]?.name ?? b ?? "—"}`
                                        : `${a ?? "—"} → ${b ?? "—"}`}
                              </div>
                            ))}
                          </td>
                          <td>{c.late_before} → {c.late_after} min</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="rc-actions">
                <button className="rc-primary" type="button" onClick={approveReplan} disabled={busy !== null || disruption.violations.length > 0}>
                  {busy === "approve-replan" ? <LoaderCircle className="dashboard-spinner" size={15} /> : <BadgeCheck size={15} />}
                  Approve replan
                </button>
                <button className="dashboard-button" type="button" onClick={dismissReplan} disabled={busy !== null}>
                  Dismiss
                </button>
                <span className="rc-muted">Changed jobs are outlined on the schedule above.</span>
              </div>
            </div>
          )}
        </section>
      )}

      <section className="dashboard-panel" aria-labelledby="rc-history">
        <div className="dashboard-panel-heading">
          <div>
            <span className="dashboard-panel-eyebrow">RECOVERY PERFORMANCE</span>
            <h2 id="rc-history">Recovery history</h2>
          </div>
        </div>
        <RecoveryHistory history={s.history} />
      </section>

      <section className="dashboard-panel" aria-labelledby="rc-log">
        <div className="dashboard-panel-heading">
          <div>
            <span className="dashboard-panel-eyebrow">AUDIT TRAIL</span>
            <h2 id="rc-log">Activity</h2>
          </div>
        </div>
        {s.events.length === 0 ? (
          <p className="rc-muted">No activity yet. Generate a recovery plan to begin.</p>
        ) : (
          <ul className="rc-log rc-audit">
            {(s.audit?.length
              ? [...s.audit].reverse().map((a) => ({ key: `${a.at}-${a.text}`, at: a.at, kind: a.kind, text: a.text }))
              : [...s.events].reverse().map((e, i) => ({ key: `${i}-${e}`, at: "", kind: e.startsWith("DISRUPTION") ? "disruption" : "approved", text: e }))
            ).map((a) => (
              <li key={a.key} className={a.kind === "disruption" ? "rc-log-bad" : ""}>
                {a.at && <time>{a.at}</time>}
                <span className={`rc-audit-kind rc-audit-${a.kind}`}>{a.kind === "approved" ? "Approved" : a.kind === "replan" ? "Replan approved" : "Disruption"}</span>
                {a.text}
              </li>
            ))}
          </ul>
        )}
      </section>
      </>)}
    </div>
  );
}

export default RecoveryCenter;
