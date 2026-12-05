import {
  AlertTriangle,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  Clock3,
  Info,
  Timer,
} from "lucide-react";
import { useEffect, useState } from "react";
import TrendPanels from "../components/analytics/TrendPanels";
import DashboardMetricCard from "../components/dashboard/DashboardMetricCard";
import { api } from "../services/api";
import type { DashboardResponse } from "../types/dashboard";
import { Bar, LoadingBars } from "../components/ui/Loading";
import TodayImpact from "../components/analytics/TodayImpact";

const DEALER_IDS = ["D1", "D2", "D3", "D4", "D5"];
const formatCount = (value: number) => value.toLocaleString();
const formatRate = (value: number | null) =>
  value === null ? "Unavailable" : `${value.toFixed(1)}%`;
const formatMinutes = (value: number | null) =>
  value === null ? "Unavailable" : `${value.toLocaleString()} min`;

type AnalyticsState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "success"; data: DashboardResponse };

function Analytics() {
  const [dealerId, setDealerId] = useState("D1");
  const [requestVersion, setRequestVersion] = useState(0);
  const [state, setState] = useState<AnalyticsState>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    api
      .getDashboard(dealerId, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setState({ status: "success", data });
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setState({
            status: "error",
            message:
              error instanceof Error
                ? error.message
                : "Analytics data could not be loaded.",
          });
        }
      });

    return () => controller.abort();
  }, [dealerId, requestVersion]);

  const retry = () => {
    setState({ status: "loading" });
    setRequestVersion((version) => version + 1);
  };

  const handleDealerChange = (nextDealerId: string) => {
    setDealerId(nextDealerId);
    setState({ status: "loading" });
  };

  if (state.status === "loading") {
    return (
      <div className="analytics-page">
        <div className="analytics-toolbar">
          <div>
            <span className="page-eyebrow">PERFORMANCE OVERVIEW</span>
            <p>Historical outcomes and currently available disruption counts.</p>
          </div>
          <DealerFilter
            dealerId={dealerId}
            onChange={handleDealerChange}
          />
        </div>
        <div className="sk-cards">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="sk-card"><Bar w="50%" h={11} /><Bar w="40%" h={26} /><Bar w="70%" h={10} /></div>)}</div>
        <section className="analytics-state"><LoadingBars label="Loading analytics…" rows={3} /></section>
      </div>
    );
  }

  if (state.status === "error") {
    return (
      <div className="analytics-page">
        <div className="analytics-toolbar">
          <div>
            <span className="page-eyebrow">PERFORMANCE OVERVIEW</span>
            <p>Historical outcomes and currently available disruption counts.</p>
          </div>
          <DealerFilter
            dealerId={dealerId}
            onChange={handleDealerChange}
          />
        </div>
        <section className="analytics-state analytics-state-error" role="alert">
          <AlertTriangle size={22} aria-hidden="true" />
          <div>
            <h2>Analytics data is unavailable</h2>
            <p>{state.message}</p>
          </div>
          <button className="dashboard-button" onClick={retry} type="button">
            Retry
          </button>
        </section>
      </div>
    );
  }

  const { data } = state;
  const { historical, resources } = data;
  const historicalHasOrders = historical.orders > 0;
  const onTimeWidth = historicalHasOrders
    ? (historical.on_time_orders / historical.orders) * 100
    : 0;
  const lateWidth = historicalHasOrders
    ? (historical.late_orders / historical.orders) * 100
    : 0;

  return (
    <div className="analytics-page">
      <TodayImpact />
      <div className="analytics-toolbar">
        <div>
          <span className="page-eyebrow">PERFORMANCE OVERVIEW</span>
          <p>
            {data.dealer_name} ({data.dealer_id}) · Historical and current
            aggregates
          </p>
        </div>
        <DealerFilter dealerId={dealerId} onChange={handleDealerChange} />
      </div>

      <section className="analytics-metrics" aria-label="Available analytics KPIs">
        <DashboardMetricCard
          label="Historical orders"
          value={formatCount(historical.orders)}
          detail="past repair orders on record"
          icon={BarChart3}
          tone="violet"
        />
        <DashboardMetricCard
          label="On-time rate"
          value={formatRate(historical.on_time_rate_pct)}
          detail={`${formatCount(historical.on_time_orders)} on-time orders`}
          icon={CheckCircle2}
          tone="green"
        />
        <DashboardMetricCard
          label="Average turnaround"
          value={formatMinutes(historical.average_turnaround_min)}
          detail="arrival to completion, past orders"
          icon={Timer}
          tone="blue"
        />
        <DashboardMetricCard
          label="Late orders"
          value={formatCount(historical.late_orders)}
          detail="past orders that finished late"
          icon={AlertTriangle}
          tone="amber"
        />
        <DashboardMetricCard
          label="Total lateness"
          value={`${formatCount(historical.total_lateness_min)} min`}
          detail="minutes late, all past orders"
          icon={Clock3}
          tone="violet"
        />
        <DashboardMetricCard
          label="Upcoming disruptions"
          value={formatCount(resources.upcoming_disruptions)}
          detail={`${formatCount(resources.technicians_with_upcoming_absence_disruptions)} technicians with upcoming absence disruptions`}
          icon={CalendarClock}
          tone="amber"
        />
      </section>

      <div className="analytics-panels">
        <section
          className="analytics-panel"
          aria-labelledby="outcomes-title"
        >
          <div className="analytics-panel-heading">
            <div>
              <span className="analytics-panel-eyebrow">HISTORICAL DATA</span>
              <h2 id="outcomes-title">Historical order outcomes</h2>
            </div>
            <BarChart3 size={18} aria-hidden="true" />
          </div>

          {historicalHasOrders ? (
            <div className="analytics-outcome-chart">
              <p>
                Outcome counts from {formatCount(historical.orders)} historical
                orders.
              </p>
              <OutcomeBar
                label="On time"
                value={historical.on_time_orders}
                total={historical.orders}
                width={onTimeWidth}
                tone="green"
              />
              <OutcomeBar
                label="Late"
                value={historical.late_orders}
                total={historical.orders}
                width={lateWidth}
                tone="amber"
              />
            </div>
          ) : (
            <div className="analytics-empty" role="status">
              <Info size={19} aria-hidden="true" />
              <p>No historical order outcome records are available for this dealer.</p>
            </div>
          )}
        </section>

        <TrendPanels key={dealerId} dealerId={dealerId} />
      </div>
    </div>
  );
}

type DealerFilterProps = {
  dealerId: string;
  onChange: (dealerId: string) => void;
};

function DealerFilter({ dealerId, onChange }: DealerFilterProps) {
  return (
    <label className="analytics-dealer-filter">
      Dealer
      <select
        onChange={(event) => onChange(event.target.value)}
        value={dealerId}
      >
        {DEALER_IDS.map((id) => (
          <option key={id} value={id}>
            {id}
          </option>
        ))}
      </select>
    </label>
  );
}

type OutcomeBarProps = {
  label: string;
  value: number;
  total: number;
  width: number;
  tone: "green" | "amber";
};

function OutcomeBar({ label, value, total, width, tone }: OutcomeBarProps) {
  return (
    <div className="analytics-outcome-row">
      <div className="analytics-outcome-label">
        <span>{label}</span>
        <strong>{formatCount(value)}</strong>
      </div>
      <div
        className="analytics-outcome-track"
        role="progressbar"
        aria-label={`${label} historical orders`}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={value}
      >
        <span
          className={`analytics-outcome-fill analytics-outcome-fill-${tone}`}
          style={{ width: `${width}%` }}
        />
      </div>
    </div>
  );
}

export default Analytics;
