import {
  AlertTriangle,
  Boxes,
  CalendarClock,
  Clock3,
  Gauge,
  LoaderCircle,
  RefreshCw,
  Users,
  Wrench,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import DashboardMetricCard from "../components/dashboard/DashboardMetricCard";
import LiveDataSimulator from "../components/dashboard/LiveDataSimulator";
import { api } from "../services/api";
import type { DashboardResponse } from "../types/dashboard";

const DEALER_IDS = ["D1", "D2", "D3", "D4", "D5"];
const count = (value: number) => value.toLocaleString();
const minutes = (value: number | null) =>
  value === null ? "Unavailable" : `${count(value)} min`;
const percentage = (value: number | null) =>
  value === null ? "Unavailable" : `${value.toFixed(1)}%`;

type DashboardState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "success"; data: DashboardResponse };

function hasDashboardData(data: DashboardResponse) {
  return (
    data.repair_orders.total > 0 ||
    data.inventory.inventory_rows > 0 ||
    data.resources.technicians > 0 ||
    data.resources.bays > 0 ||
    data.resources.upcoming_disruptions > 0 ||
    data.historical.orders > 0
  );
}

function ControlTower() {
  const [dealerId, setDealerId] = useState("D1");
  const [state, setState] = useState<DashboardState>({ status: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
  const [lastRefreshedAt, setLastRefreshedAt] = useState<string | null>(null);
  const activeDealerId = useRef(dealerId);

  const refreshDatabase = useCallback(
    async (generatedOrder?: { dealerId: string; roId: string }) => {
      const selectedDealerId = activeDealerId.current;
      const [dashboard, repairOrders, generatedOrders] = await Promise.all([
        api.getDashboard(selectedDealerId),
        api.getRepairOrders(
          { dealer_id: selectedDealerId, page: 1, page_size: 1 },
        ),
        generatedOrder
          ? api.getRepairOrders(
              {
                dealer_id: generatedOrder.dealerId,
                page: 1,
                page_size: 20,
                q: generatedOrder.roId,
              },
            )
          : Promise.resolve(null),
      ]);

      if (
        generatedOrder &&
        !generatedOrders?.items.some(
          (order) => order.ro_id === generatedOrder.roId,
        )
      ) {
        throw new Error(
          `Generated order ${generatedOrder.roId} was not found in refreshed Repair Orders.`,
        );
      }

      if (selectedDealerId !== activeDealerId.current) return;

      setState({ status: "success", data: dashboard });
      setLastRefreshedAt(new Date().toISOString());
      return repairOrders;
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();

    Promise.all([
      api.getDashboard(dealerId, controller.signal),
      api.getRepairOrders(
        { dealer_id: dealerId, page: 1, page_size: 1 },
        controller.signal,
      ),
    ])
      .then(([dashboard]) => {
        if (!controller.signal.aborted) {
          setState({ status: "success", data: dashboard });
          setLastRefreshedAt(new Date().toISOString());
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setState({
            status: "error",
            message:
              error instanceof Error
                ? error.message
                : "Dashboard data could not be loaded.",
          });
        }
      });

    return () => controller.abort();
  }, [dealerId, requestVersion]);

  const retry = () => {
    setState({ status: "loading" });
    setRequestVersion((version) => version + 1);
  };

  const refreshAfterGeneration = async (order: {
    dealerId: string;
    roId: string;
  }) => {
    setState({ status: "loading" });
    try {
      await refreshDatabase(order);
    } catch (error: unknown) {
      setState({
        status: "error",
        message:
          error instanceof Error
            ? error.message
            : "Fresh Control Tower data could not be loaded.",
      });
      throw error;
    }
  };

  const data = state.status === "success" ? state.data : null;

  return (
    <div className="control-tower">
      <div className="dashboard-intro">
        <div>
          <span className="page-eyebrow">DATABASE OVERVIEW</span>
          <label className="control-tower-dealer-filter">
            Dealer
            <select
              onChange={(event) => {
                activeDealerId.current = event.target.value;
                setState({ status: "loading" });
                setDealerId(event.target.value);
              }}
              value={dealerId}
            >
              {DEALER_IDS.map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button
          className="dashboard-button"
          onClick={retry}
          type="button"
          aria-label="Refresh database data"
          disabled={state.status === "loading"}
        >
          {state.status === "loading" ? (
            <LoaderCircle
              className="dashboard-spinner"
              size={15}
              aria-hidden="true"
            />
          ) : (
            <RefreshCw size={15} aria-hidden="true" />
          )}
          Refresh DB
        </button>
      </div>

      <LiveDataSimulator
        lastRefreshedAt={lastRefreshedAt}
        onRefreshDb={refreshAfterGeneration}
      />

      {state.status === "loading" && (
        <section className="dashboard-state" role="status" aria-live="polite">
          <LoaderCircle
            className="dashboard-spinner"
            size={24}
            aria-hidden="true"
          />
          <span>Loading fresh Control Tower data for {dealerId}…</span>
        </section>
      )}

      {state.status === "error" && (
        <section className="dashboard-state dashboard-state-error" role="alert">
          <AlertTriangle size={22} aria-hidden="true" />
          <div>
            <h2>Dashboard data is unavailable</h2>
            <p>{state.message}</p>
          </div>
          <button className="dashboard-button" onClick={retry} type="button">
            <RefreshCw size={15} aria-hidden="true" />
            Retry
          </button>
        </section>
      )}

      {data && !hasDashboardData(data) && (
        <section className="dashboard-state dashboard-state-empty" role="status">
          <Boxes size={23} aria-hidden="true" />
          <div>
            <h2>No dashboard data for {data.dealer_id}</h2>
            <p>The API returned no orders, inventory, resources, or history.</p>
          </div>
          <button className="dashboard-button" onClick={retry} type="button">
            <RefreshCw size={15} aria-hidden="true" />
            Refresh DB
          </button>
        </section>
      )}

      {data && hasDashboardData(data) && (
        <>
      <section className="dashboard-metrics" aria-label="Dashboard metrics">
        <DashboardMetricCard
          label="Repair orders"
          value={count(data.repair_orders.total)}
          detail={`${count(data.repair_orders.urgency_3)} urgency 3 orders`}
          icon={Wrench}
          tone="violet"
        />
        <DashboardMetricCard
          label="Historical on-time rate"
          value={percentage(data.historical.on_time_rate_pct)}
          detail={`${count(data.historical.on_time_orders)} on time of ${count(data.historical.orders)} history orders`}
          icon={Clock3}
          tone="green"
        />
        <DashboardMetricCard
          label="Low-stock inventory rows"
          value={count(data.inventory.low_stock_rows)}
          detail={`${count(data.inventory.out_of_stock_rows)} out of stock`}
          icon={Boxes}
          tone="amber"
        />
        <DashboardMetricCard
          label="Upcoming disruptions"
          value={count(data.resources.upcoming_disruptions)}
          detail={`${count(data.resources.technicians_with_upcoming_absence_disruptions)} technicians with upcoming absence disruptions`}
          icon={CalendarClock}
          tone="blue"
        />
      </section>

      <div className="dashboard-panels">
        <section className="dashboard-panel" aria-labelledby="urgency-heading">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">WORKLOAD</span>
              <h2 id="urgency-heading">Urgency distribution</h2>
            </div>
            <Wrench size={18} aria-hidden="true" />
          </div>
          {data.repair_orders.total === 0 ? (
            <p className="dashboard-empty-note">No repair orders recorded.</p>
          ) : (
            <div className="urgency-list">
              {([3, 2, 1] as const).map((urgency) => {
                const value = data.repair_orders[`urgency_${urgency}`];
                const width = (value / data.repair_orders.total) * 100;
                return (
                  <div className="urgency-row" key={urgency}>
                    <div className="urgency-label">
                      <span className={`urgency-dot urgency-dot-${urgency}`} />
                      <span>Urgency {urgency}</span>
                    </div>
                    <div
                      className="urgency-track"
                      role="progressbar"
                      aria-label={`Urgency ${urgency} share`}
                      aria-valuemin={0}
                      aria-valuemax={data.repair_orders.total}
                      aria-valuenow={value}
                    >
                      <span
                        className={`urgency-fill urgency-fill-${urgency}`}
                        style={{ width: `${width}%` }}
                      />
                    </div>
                    <strong>{count(value)}</strong>
                  </div>
                );
              })}
            </div>
          )}
          <p className="dashboard-panel-footnote">
            Counts are from the dealer’s repair-order records.
          </p>
        </section>

        <section className="dashboard-panel" aria-labelledby="inventory-heading">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">PARTS NETWORK</span>
              <h2 id="inventory-heading">Inventory health</h2>
            </div>
            <Boxes size={18} aria-hidden="true" />
          </div>
          {data.inventory.inventory_rows === 0 ? (
            <p className="dashboard-empty-note">No inventory records found.</p>
          ) : (
            <>
              <div className="inventory-total">
                <strong>{count(data.inventory.inventory_rows)}</strong>
                <span>inventory rows</span>
              </div>
              <div className="dashboard-breakdown">
                <div>
                  <span>At or below reorder point</span>
                  <strong>{count(data.inventory.low_stock_rows)}</strong>
                </div>
                <div>
                  <span>No available stock</span>
                  <strong>{count(data.inventory.out_of_stock_rows)}</strong>
                </div>
              </div>
            </>
          )}
        </section>

        <section className="dashboard-panel" aria-labelledby="disruptions-heading">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">RESOURCE CONTEXT</span>
              <h2 id="disruptions-heading">Upcoming disruptions</h2>
            </div>
            <AlertTriangle size={18} aria-hidden="true" />
          </div>
          <div className="resource-summary">
            <div className="resource-summary-item">
              <CalendarClock size={17} aria-hidden="true" />
              <span>Disruption records</span>
              <strong>{count(data.resources.upcoming_disruptions)}</strong>
            </div>
            <div className="resource-summary-item">
              <Users size={17} aria-hidden="true" />
              <span>Technicians with absence disruptions</span>
              <strong>
                {count(
                  data.resources.technicians_with_upcoming_absence_disruptions,
                )}
              </strong>
            </div>
            <div className="resource-summary-item">
              <Wrench size={17} aria-hidden="true" />
              <span>Technicians / bays in source data</span>
              <strong>
                {count(data.resources.technicians)} / {count(data.resources.bays)}
              </strong>
            </div>
          </div>
          <p className="dashboard-panel-footnote">
            This response includes disruption counts, not event-level details or
            current availability.
          </p>
        </section>

        <section className="dashboard-panel" aria-labelledby="history-heading">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">COMPLETED WORK</span>
              <h2 id="history-heading">Historical performance</h2>
            </div>
            <Clock3 size={18} aria-hidden="true" />
          </div>
          {data.historical.orders === 0 ? (
            <p className="dashboard-empty-note">No history is available.</p>
          ) : (
            <div className="dashboard-breakdown history-breakdown">
              <div>
                <span>Historical orders</span>
                <strong>{count(data.historical.orders)}</strong>
              </div>
              <div>
                <span>On time</span>
                <strong>
                  {count(data.historical.on_time_orders)} (
                  {percentage(data.historical.on_time_rate_pct)})
                </strong>
              </div>
              <div>
                <span>Late orders</span>
                <strong>{count(data.historical.late_orders)}</strong>
              </div>
              <div>
                <span>Average turnaround</span>
                <strong>{minutes(data.historical.average_turnaround_min)}</strong>
              </div>
              <div>
                <span>Total lateness</span>
                <strong>{minutes(data.historical.total_lateness_min)}</strong>
              </div>
            </div>
          )}
        </section>

        <section className="dashboard-panel dashboard-panel-wide" aria-labelledby="utilization-heading">
          <div className="dashboard-panel-heading">
            <div>
              <span className="dashboard-panel-eyebrow">SCHEDULE METRICS</span>
              <h2 id="utilization-heading">Utilization</h2>
            </div>
            <Gauge size={18} aria-hidden="true" />
          </div>
          <div className="utilization-values">
            <div>
              <span>Technician utilization</span>
              <strong>{percentage(data.technician_utilization_pct)}</strong>
            </div>
            <div>
              <span>Bay utilization</span>
              <strong>{percentage(data.bay_utilization_pct)}</strong>
            </div>
          </div>
          <ul className="dashboard-notes">
            {data.kpi_notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      </div>
        </>
      )}
    </div>
  );
}

export default ControlTower;
