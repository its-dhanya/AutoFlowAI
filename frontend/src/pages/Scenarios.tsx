import { AlertTriangle, CheckCircle2, CircleX, LoaderCircle, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import type { ScenarioInfo, ScenarioKpis, ScenarioRun, ScenarioStep } from "../types/scenarios";
import { count, errorText, rupees } from "../utils/ops";

function KpiLine({ k }: { k: ScenarioKpis }) {
  return (
    <span>
      {k.scheduled}/{k.repair_orders} scheduled · {k.late_orders} late · weighted lateness {count(k.weighted_lateness)} ·
      parts {rupees(k.sourcing_cost)}
    </span>
  );
}

function Step({ n, step }: { n: number; step: ScenarioStep }) {
  return (
    <li className="sc-step">
      <span className="sc-n">{n}</span>
      <div>
        <strong>{step.title}</strong>
        <p>{step.detail}</p>
        {step.before && step.after && (
          <p className="sc-kpis">
            <b>Before:</b> <KpiLine k={step.before} />
            <br />
            <b>After:</b> <KpiLine k={step.after} />
          </p>
        )}
        {!step.before && step.after && (
          <p className="sc-kpis">
            <KpiLine k={step.after} />
          </p>
        )}
      </div>
    </li>
  );
}

function Scenarios() {
  const [list, setList] = useState<ScenarioInfo[]>([]);
  const [running, setRunning] = useState<string | null>(null);
  const [runs, setRuns] = useState<Record<string, ScenarioRun>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api.getScenarios(controller.signal).then(setList).catch(() => undefined);
    return () => controller.abort();
  }, []);

  const run = async (id: string) => {
    setRunning(id);
    setError(null);
    try {
      const r = await api.runScenario(id);
      setRuns((x) => ({ ...x, [id]: r }));
      setOpen(id);
    } catch (e: unknown) {
      setError(errorText(e, "The scenario could not run."));
    } finally {
      setRunning(null);
    }
  };

  const shown = open ? runs[open] : null;

  return (
    <div className="rc-page">
      <div className="page-intro">
        <span className="page-eyebrow">GUIDED DEMOS</span>
        <h2>Watch AutoFlow handle a bad day</h2>
        <p>Pick a scenario and run it. Each one resets the floor, runs the planner and checks every result independently.</p>
      </div>
      <div className="rc-alert" role="note">
        <AlertTriangle size={16} aria-hidden="true" />
        <div>
          Each run resets today’s floor and replaces any approved plan, then drives the real planner step by step and
          re-checks the result independently. A run takes 20–40 seconds. Afterwards the Recovery Center shows the
          resulting plan.
        </div>
      </div>
      {error && (
        <div className="rc-alert rc-alert-error" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <div>{error}</div>
        </div>
      )}

      <div className="sc-cards">
        {list.map((s) => {
          const r = runs[s.id];
          return (
            <section key={s.id} className={`dashboard-panel sc-card ${open === s.id ? "sc-card-open" : ""}`}>
              <h2>{s.title}</h2>
              <p className="rc-muted">{s.blurb}</p>
              <div className="sc-actions">
                <button className="dashboard-button" type="button" onClick={() => void run(s.id)} disabled={running !== null}>
                  {running === s.id ? <LoaderCircle className="dashboard-spinner" size={15} /> : <Play size={15} />}
                  {running === s.id ? "Running…" : r ? "Run again" : "Run scenario"}
                </button>
                {r && (
                  <button className="today-link" type="button" onClick={() => setOpen(s.id)}>
                    {r.passed ? <CheckCircle2 size={14} /> : <CircleX size={14} />} {r.checks.filter((c) => c.ok).length}/
                    {r.checks.length} checks · {r.seconds}s
                  </button>
                )}
              </div>
            </section>
          );
        })}
      </div>

      {shown && (
        <section className="dashboard-panel" aria-labelledby="sc-result">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">{shown.passed ? "ALL CHECKS PASSED" : "SOME CHECKS FAILED"}</span>
              <h2 id="sc-result">{shown.title}</h2>
            </div>
            <Link className="today-link" to="/recovery-center">
              Open in Recovery Center →
            </Link>
          </div>
          <p>{shown.summary}</p>

          <h3 className="sc-h">What happened</h3>
          <ol className="sc-steps">
            {shown.steps.map((s, i) => (
              <Step key={`${i}-${s.title}`} n={i + 1} step={s} />
            ))}
          </ol>

          <h3 className="sc-h">Independent checks</h3>
          <p className="rc-muted">Recomputed from the finished schedule and sourcing, not taken from the solver.</p>
          <ul className="sc-checks">
            {shown.checks.map((c) => (
              <li key={c.label} className={c.ok ? "sc-pass" : "sc-fail"}>
                {c.ok ? <CheckCircle2 size={15} aria-hidden="true" /> : <CircleX size={15} aria-hidden="true" />}
                <span>
                  {c.label}
                  {c.detail && <em className="rc-muted"> · {c.detail}</em>}
                </span>
              </li>
            ))}
          </ul>
          <p className="rc-muted ba-note">Simulated results on this day’s data; nothing here is a forecast.</p>
        </section>
      )}
    </div>
  );
}

export default Scenarios;
