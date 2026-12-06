import { useMemo, useState } from "react";
import type { SourcingDecision } from "../../types/recovery";
import { rupees } from "../../utils/ops";

const STEPS = [0, 5, 10, 20, 40, 80, 150, 300];

/** How the sourcing choice moves with the price of one late minute. Re-prices the options the planner already tried. */
export default function PriceSensitivity({ decision }: { decision: SourcingDecision }) {
  const front = useMemo(() => decision.frontier ?? [], [decision.frontier]);
  const start = Math.max(0, STEPS.indexOf(decision.rs_per_weighted_late_min));
  const [step, setStep] = useState(start);
  const price = STEPS[step];
  const pick = useMemo(
    () => front.reduce((best, o) => (o.parts_rs + price * o.lateness_pts < best.parts_rs + price * best.lateness_pts ? o : best), front[0]),
    [front, price],
  );
  if (front.length < 2 || !pick) return null;
  const cheapest = front.reduce((b, o) => (o.parts_rs < b.parts_rs ? o : b), front[0]);
  const parts = pick.parts_rs - cheapest.parts_rs;
  return (
    <div className="ps">
      <div className="ps-head">
        <strong>What if a late minute costs more or less?</strong>
        <span className="rc-muted">Drag to change the price of one late minute (urgency-weighted).</span>
      </div>
      <div className="ps-slider">
        <input type="range" min={0} max={STEPS.length - 1} step={1} value={step} onChange={(e) => setStep(Number(e.target.value))} aria-label="Price of a late minute" />
        <b>{rupees(price)} / min{price === decision.rs_per_weighted_late_min ? " · used in this plan" : ""}</b>
      </div>
      <div className="ps-cards">
        <div><span>Parts and fees</span><strong>{rupees(pick.parts_rs)}</strong>{parts > 0 && <small>{rupees(parts)} more than the cheapest mix</small>}</div>
        <div><span>Weighted lateness</span><strong>{pick.lateness_pts.toLocaleString("en-IN")}</strong><small>= {rupees(pick.lateness_pts * price)} at this price</small></div>
        <div><span>Carried to tomorrow</span><strong>{pick.deferred}</strong><small>counted, not priced</small></div>
        <div><span>Sources used</span><strong>{pick.dealers.join(" · ") || "none"}</strong></div>
      </div>
      <p className="rc-muted ps-note">Quick estimates from {front.length} of the {decision.options_evaluated} source mixes the planner tried, not a full re-plan. A higher price makes the planner pay more for parts that arrive sooner.</p>
    </div>
  );
}
