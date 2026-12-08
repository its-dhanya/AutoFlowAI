import { useMemo, useState } from "react";
import type { SourcingDecision } from "../../types/recovery";
import { rupees } from "../../utils/ops";

const STEPS = [0, 5, 10, 20, 40, 80, 150, 300];

/** How the sourcing choice moves with the price of one late minute. Re-prices the options the planner already tried. */
export default function PriceSensitivity({ decision }: { decision: SourcingDecision }) {
  // Finishing more cars today comes first (as in the planner), so the price only chooses among the options that
  // carry the fewest jobs over to tomorrow.
  const front = useMemo(() => {
    const all = decision.frontier ?? [];
    const fewest = Math.min(...all.map((o) => o.deferred));
    return all.filter((o) => o.deferred === fewest);
  }, [decision.frontier]);
  const start = Math.max(0, STEPS.indexOf(decision.rs_per_weighted_late_min));
  const [step, setStep] = useState(start);
  const price = STEPS[step];
  const pick = useMemo(
    () => front.reduce((best, o) => (o.parts_rs + price * o.lateness_pts < best.parts_rs + price * best.lateness_pts ? o : best), front[0]),
    [front, price],
  );
  if (front.length < 2 || !pick) return null;
  const cheapest = front.reduce((b, o) => (o.parts_rs < b.parts_rs ? o : b), front[0]);
  // Prices at which the best mix changes: where paying more for parts starts to beat the lateness it removes.
  const sorted = [...front].sort((a, b) => a.parts_rs - b.parts_rs || b.lateness_pts - a.lateness_pts);
  const switches: { at: number; to: string }[] = [];
  let cur = sorted[0];
  while (cur) {
    const better = sorted
      .filter((o) => o.lateness_pts < cur.lateness_pts && o.parts_rs > cur.parts_rs)
      .map((o) => ({ o, at: (o.parts_rs - cur.parts_rs) / (cur.lateness_pts - o.lateness_pts) }))
      .sort((a, b) => a.at - b.at)[0];
    if (!better) break;
    switches.push({ at: Math.ceil(better.at), to: better.o.dealers.join(" · ") || "none" });
    cur = better.o;
  }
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
        <div><span>Total at this price</span><strong>{rupees(pick.parts_rs + price * pick.lateness_pts)}</strong><small>parts + lateness, changes with every step</small></div>
        <div><span>Sources used</span><strong>{pick.dealers.join(" · ") || "none"}</strong></div>
      </div>
      <table className="rc-table ps-table">
        <thead><tr><th>Source mix</th><th>Parts</th><th>Lateness</th><th>Total at {rupees(price)}/min</th></tr></thead>
        <tbody>
          {sorted.map((o) => (
            <tr key={o.dealers.join("|") + o.parts_rs + o.lateness_pts} className={o === pick ? "ps-best" : undefined}>
              <td>{o.dealers.join(" · ") || "none"}{o === pick ? " ← planner's pick" : ""}</td>
              <td>{rupees(o.parts_rs)}</td>
              <td>{o.lateness_pts.toLocaleString("en-IN")} pts{o.deferred ? ` · ${o.deferred} carried over` : ""}</td>
              <td>{rupees(o.parts_rs + price * o.lateness_pts)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="ps-switch">
        {switches.length
          ? switches.map((w) => `Above ₹${w.at}/min the planner switches to ${w.to}.`).join(" ")
          : "No price changes the choice: one source mix is best at every price."}
        {" "}{price >= (switches[0]?.at ?? Infinity) ? "At this price it already has." : "At this price it keeps the cheaper mix."}
      </p>
      <p className="rc-muted ps-note">Quick estimates from {front.length} of the {decision.options_evaluated} source mixes the planner tried, not a full re-plan. A higher price makes the planner pay more for parts that arrive sooner.</p>
    </div>
  );
}
