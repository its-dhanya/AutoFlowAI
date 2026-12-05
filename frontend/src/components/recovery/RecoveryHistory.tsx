import type { RecoveryHistoryEntry } from "../../types/dashboard";
import type { RecoveryPolicy } from "../../types/recovery";
import { POLICY_LABEL, count, rupees } from "../../utils/ops";

/** Every plan approved today: the first recovery plan and each replan after a disruption. */
function RecoveryHistory({ history }: { history: RecoveryHistoryEntry[] }) {
  if (history.length === 0) return <p className="rc-muted">No recovery plan approved yet.</p>;
  return (
    <table className="rc-table">
      <thead>
        <tr>
          <th>#</th>
          <th>Trigger</th>
          <th>Plan</th>
          <th>Scheduled</th>
          <th>Late jobs</th>
          <th>Weighted lateness</th>
          <th>Sourcing cost</th>
        </tr>
      </thead>
      <tbody>
        {history.map((h) => (
          <tr key={h.n}>
            <td>{h.n}</td>
            <td>{h.trigger}</td>
            <td>{POLICY_LABEL[h.policy as RecoveryPolicy] ?? h.policy}</td>
            <td>{h.kpis.scheduled} / {h.kpis.repair_orders}</td>
            <td>{count(h.kpis.late_orders)}</td>
            <td>{count(h.kpis.weighted_lateness)}</td>
            <td>{rupees(h.kpis.sourcing_cost)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default RecoveryHistory;
