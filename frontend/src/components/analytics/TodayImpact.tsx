import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import type { RecoveryPlanResponse } from "../../types/recovery";
import { POLICY_LABEL } from "../../utils/ops";
import BeforeAfter from "../recovery/BeforeAfter";
import { Bar } from "../ui/Loading";

/** Today's results: the recovery plan against doing nothing smart. Needs a plan, which takes a moment on first load. */
function TodayImpact() {
  const [plans, setPlans] = useState<RecoveryPlanResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    api.planRecovery().then((p) => live && setPlans(p)).catch(() => live && setFailed(true));
    return () => { live = false; };
  }, []);

  return (
    <section className="dashboard-panel impact">
      <div className="impact-head">
        <div>
          <span className="page-eyebrow">TODAY’S IMPACT</span>
          <h2>Before and after AutoFlow</h2>
        </div>
        <Link className="today-link" to="/recovery-center">Open Recovery Center</Link>
      </div>
      {plans ? (
        <BeforeAfter baseline={plans.baseline.kpis} plan={plans.plans.balanced.kpis} planLabel={POLICY_LABEL.balanced} />
      ) : failed ? (
        <p className="rc-muted">Couldn’t build today’s plan. Open the Recovery Center to see why.</p>
      ) : (
        <div className="sk-block sk-plain" role="status" aria-label="Building today’s comparison">
          {[0, 1, 2, 3, 4].map((i) => <Bar key={i} w={`${95 - i * 9}%`} h={16} />)}
          <span className="sk-label">Building today’s comparison…</span>
        </div>
      )}
    </section>
  );
}

export default TodayImpact;
