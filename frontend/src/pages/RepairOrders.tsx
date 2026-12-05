import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  LoaderCircle,
  RefreshCw,
  Search,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useOperationsState } from "../hooks/useOperationsState";
import { api } from "../services/api";
import type { DashboardState } from "../types/dashboard";
import { clock } from "../utils/ops";
import type {
  RepairOrderApiItem,
  RepairOrdersResponse,
} from "../types/repairOrders";

const INITIAL_DEALER_ID = "D1";
const PAGE_SIZE_OPTIONS = [10, 20, 50, 100];
const formatCount = (value: number) => value.toLocaleString();

type OrdersState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "success"; data: RepairOrdersResponse };

function formatDate(value: string) {
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
      });
}

function summarizeParts(order: RepairOrderApiItem) {
  if (order.required_parts.length === 0) return "No parts listed";
  const summary = order.required_parts
    .slice(0, 2)
    .map((part) => `${part.name} ×${part.qty}`)
    .join(", ");
  const remaining = order.required_parts.length - 2;
  return remaining > 0 ? `${summary} +${remaining} more` : summary;
}

/** Where an order stands on today's plan (only orders the recovery planner is scheduling). */
function planStatus(ops: DashboardState | null, id: string) {
  if (!ops) return null;
  const entry = ops.schedule[id];
  if (!entry && !ops.ros.some((r) => r.id === id)) return null;
  if (entry && !entry.deferred && entry.start !== null) {
    return {
      tone: entry.late ? "bad" : "good",
      text: `${clock(entry.start)}–${clock(entry.end)}`,
      sub: `${entry.tech ? ops.techs[entry.tech]?.name ?? entry.tech : ""}${
        entry.bay ? ` · ${ops.bays[entry.bay]?.name ?? entry.bay}` : ""
      }${entry.late ? ` · ${entry.late} min late` : ""}`,
    };
  }
  if (!ops.approved && ops.shortages.blocked.includes(id)) {
    return { tone: "bad", text: "Waiting on parts", sub: "needs a recovery plan" };
  }
  if (entry?.deferred) {
    return {
      tone: entry.reason === "carried_over" ? "warn" : "bad",
      text: entry.label ?? "Not scheduled",
      sub: entry.reason === "carried_over" ? "ready, but past closing time" : "",
    };
  }
  return { tone: "warn", text: "Not on the plan yet", sub: "arrived after the plan" };
}

function RepairOrders() {
  const { state: opsState } = useOperationsState(15000);
  const ops = opsState.data;
  const [day, setDay] = useState<number | undefined>(0);
  const [dealerInput, setDealerInput] = useState(INITIAL_DEALER_ID);
  const [dealerId, setDealerId] = useState(INITIAL_DEALER_ID);
  const [searchText, setSearchText] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [urgency, setUrgency] = useState<number | undefined>();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [requestVersion, setRequestVersion] = useState(0);
  const [state, setState] = useState<OrdersState>({ status: "loading" });

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setDebouncedSearch(searchText.trim());
    }, 300);
    return () => window.clearTimeout(timeout);
  }, [searchText]);

  useEffect(() => {
    if (searchText.trim() !== debouncedSearch) return;

    const controller = new AbortController();
    api
      .getRepairOrders(
        {
          dealer_id: dealerId,
          page,
          page_size: pageSize,
          urgency,
          q: debouncedSearch || undefined,
          day_index: day,
        },
        controller.signal,
      )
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
                : "Repair orders could not be loaded.",
          });
        }
      });

    return () => controller.abort();
  }, [
    dealerId,
    page,
    pageSize,
    urgency,
    day,
    searchText,
    debouncedSearch,
    requestVersion,
  ]);

  const retry = () => {
    setState({ status: "loading" });
    setRequestVersion((version) => version + 1);
  };

  const handleDealerSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const nextDealerId = dealerInput.trim();
    if (!nextDealerId) return;
    setState({ status: "loading" });
    setPage(1);
    setSelectedOrderId(null);
    setDealerId(nextDealerId);
    setRequestVersion((version) => version + 1);
  };

  const handleSearchChange = (value: string) => {
    setSearchText(value);
    setPage(1);
    setSelectedOrderId(null);
    setState({ status: "loading" });
  };

  const handleUrgencyChange = (value: string) => {
    setUrgency(value ? Number(value) : undefined);
    setPage(1);
    setSelectedOrderId(null);
    setState({ status: "loading" });
  };

  const handlePageSizeChange = (value: string) => {
    setPageSize(Number(value));
    setPage(1);
    setSelectedOrderId(null);
    setState({ status: "loading" });
  };

  const handlePageChange = (nextPage: number) => {
    setPage(nextPage);
    setSelectedOrderId(null);
    setState({ status: "loading" });
  };

  const data = state.status === "success" ? state.data : null;
  const selectedOrder =
    data?.items.find((order) => order.ro_id === selectedOrderId) ??
    data?.items[0] ??
    null;
  const total = data?.pagination.total ?? 0;
  const firstResult = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const lastResult = Math.min(page * pageSize, total);

  return (
    <div className="repair-orders-page">
      <div className="repair-orders-heading">
        <div>
          <span className="page-eyebrow">WORKSHOP RECORDS</span>
          <p>Live repair order records for dealer {dealerId}.</p>
        </div>
        {data && (
          <span className="repair-orders-total">
            {formatCount(data.pagination.total)} orders
          </span>
        )}
      </div>

      <div className="repair-orders-toolbar">
        <form className="repair-order-dealer-filter" onSubmit={handleDealerSubmit}>
          <label className="repair-order-field">
            Dealer ID
            <input
              autoComplete="off"
              maxLength={32}
              onChange={(event) => setDealerInput(event.target.value)}
              pattern="\S+"
              required
              value={dealerInput}
            />
          </label>
          <button className="dashboard-button" type="submit">
            Apply
          </button>
        </form>

        <label className="repair-order-field repair-order-search">
          Search repair orders
          <span className="repair-order-input-wrap">
            <Search size={16} aria-hidden="true" />
            <input
              maxLength={100}
              onChange={(event) => handleSearchChange(event.target.value)}
              placeholder="RO ID, job, reason, make or model"
              type="search"
              value={searchText}
            />
          </span>
        </label>

        <label className="repair-order-field">
          Day
          <select
            onChange={(event) => {
              setDay(event.target.value === "" ? undefined : Number(event.target.value));
              setPage(1);
              setSelectedOrderId(null);
              setState({ status: "loading" });
            }}
            value={day ?? ""}
          >
            <option value="">All days</option>
            {Array.from({ length: 10 }, (_, i) => i).map((d) => (
              <option key={d} value={d}>
                {d === (ops?.source?.day ?? 0) ? `Day ${d} · planned day` : `Day ${d}`}
              </option>
            ))}
          </select>
        </label>

        <label className="repair-order-field">
          Urgency
          <select
            onChange={(event) => handleUrgencyChange(event.target.value)}
            value={urgency ?? ""}
          >
            <option value="">All urgencies</option>
            <option value="1">Urgency 1</option>
            <option value="2">Urgency 2</option>
            <option value="3">Urgency 3</option>
          </select>
        </label>

        <label className="repair-order-field">
          Rows per page
          <select
            onChange={(event) => handlePageSizeChange(event.target.value)}
            value={pageSize}
          >
            {PAGE_SIZE_OPTIONS.map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
      </div>

      {state.status === "loading" && (
        <section className="repair-orders-state" role="status" aria-live="polite">
          <LoaderCircle
            className="dashboard-spinner"
            size={23}
            aria-hidden="true"
          />
          <span>Loading repair orders…</span>
        </section>
      )}

      {state.status === "error" && (
        <section
          className="repair-orders-state repair-orders-state-error"
          role="alert"
        >
          <AlertTriangle size={22} aria-hidden="true" />
          <div>
            <h2>Repair orders are unavailable</h2>
            <p>{state.message}</p>
          </div>
          <button className="dashboard-button" onClick={retry} type="button">
            <RefreshCw size={15} aria-hidden="true" />
            Retry
          </button>
        </section>
      )}

      {data && data.items.length === 0 && (
        <section className="repair-orders-state" role="status">
          <div>
            <h2>No repair orders found</h2>
            <p>
              No records match the selected dealer and filters. Try changing
              your search or urgency.
            </p>
          </div>
          <button className="dashboard-button" onClick={retry} type="button">
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
        </section>
      )}

      {data && data.items.length > 0 && (
        <>
          <div className="repair-orders-workspace">
            <section
              className="repair-orders-list"
              aria-label="Repair orders list"
            >
              <div className="repair-orders-table-scroll">
                <table className="repair-orders-table">
                  <thead>
                    <tr>
                      <th scope="col">RO ID</th>
                      <th scope="col">Vehicle</th>
                      <th scope="col">Job / skill</th>
                      <th scope="col">Urgency</th>
                      <th scope="col">Date</th>
                      <th scope="col">Duration</th>
                      <th scope="col">Plan</th>
                      <th scope="col">Required parts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((order) => (
                      <tr
                        className={
                          selectedOrder?.ro_id === order.ro_id
                            ? "repair-order-row repair-order-row-selected"
                            : "repair-order-row"
                        }
                        key={order.ro_id}
                      >
                        <td>
                          <button
                            aria-pressed={selectedOrder?.ro_id === order.ro_id}
                            className="repair-order-id-button"
                            onClick={() => setSelectedOrderId(order.ro_id)}
                            type="button"
                          >
                            {order.ro_id}
                          </button>
                        </td>
                        <td>
                          <span className="repair-order-cell-primary">
                            {order.vehicle.year} {order.vehicle.make}{" "}
                            {order.vehicle.model}
                          </span>
                          <span className="repair-order-cell-secondary">
                            {order.vehicle.vehicle_id}
                          </span>
                        </td>
                        <td>
                          <span className="repair-order-cell-primary">
                            {order.job}
                          </span>
                          <span className="repair-order-cell-secondary">
                            {order.skill}
                          </span>
                        </td>
                        <td>
                          <span
                            className={`repair-order-urgency repair-order-urgency-${order.urgency_1to3}`}
                          >
                            Urgency {order.urgency_1to3}
                          </span>
                        </td>
                        <td>{formatDate(order.date)}</td>
                        <td>{formatCount(order.duration_min)} min</td>
                        <td>
                          {(() => {
                            const p = planStatus(ops, order.ro_id);
                            if (!p) return <span className="rc-muted">—</span>;
                            return (
                              <>
                                <span className={`rc-tag rc-tag-${p.tone === "good" ? "good" : p.tone === "bad" ? "bad" : ""}`} style={{ marginLeft: 0 }}>
                                  {p.text}
                                </span>
                                {p.sub && <span className="rc-sub">{p.sub}</span>}
                              </>
                            );
                          })()}
                        </td>
                        <td className="repair-order-parts-summary">
                          {summarizeParts(order)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="repair-orders-pagination">
                <span>
                  Showing {formatCount(firstResult)}–{formatCount(lastResult)} of{" "}
                  {formatCount(total)}
                </span>
                <div>
                  <button
                    aria-label="Previous page"
                    className="dashboard-button"
                    disabled={page <= 1}
                    onClick={() => handlePageChange(page - 1)}
                    type="button"
                  >
                    <ChevronLeft size={16} aria-hidden="true" />
                    Previous
                  </button>
                  <span>
                    Page {page} of {data.pagination.total_pages}
                  </span>
                  <button
                    aria-label="Next page"
                    className="dashboard-button"
                    disabled={page >= data.pagination.total_pages}
                    onClick={() => handlePageChange(page + 1)}
                    type="button"
                  >
                    Next
                    <ChevronRight size={16} aria-hidden="true" />
                  </button>
                </div>
              </div>
            </section>

            {selectedOrder && (
              <aside
                className="repair-order-detail"
                aria-label={`Details for ${selectedOrder.ro_id}`}
              >
                <div className="repair-order-detail-heading">
                  <div>
                    <span className="page-eyebrow">ORDER DETAILS</span>
                    <h2>{selectedOrder.ro_id}</h2>
                  </div>
                  <span
                    className={`repair-order-urgency repair-order-urgency-${selectedOrder.urgency_1to3}`}
                  >
                    Urgency {selectedOrder.urgency_1to3}
                  </span>
                </div>

                <section className="repair-order-vehicle">
                  <span className="repair-order-detail-label">VEHICLE</span>
                  <strong>
                    {selectedOrder.vehicle.year} {selectedOrder.vehicle.make}{" "}
                    {selectedOrder.vehicle.model}
                  </strong>
                  <span>
                    {selectedOrder.vehicle.vehicle_id} ·{" "}
                    {formatCount(selectedOrder.vehicle.mileage_km)} km
                  </span>
                </section>

                <dl className="repair-order-detail-grid">
                  <div>
                    <dt>Job</dt>
                    <dd>{selectedOrder.job}</dd>
                  </div>
                  <div>
                    <dt>Skill</dt>
                    <dd>{selectedOrder.skill}</dd>
                  </div>
                  <div>
                    <dt>Date</dt>
                    <dd>{formatDate(selectedOrder.date)}</dd>
                  </div>
                  <div>
                    <dt>Duration</dt>
                    <dd>{formatCount(selectedOrder.duration_min)} min</dd>
                  </div>
                  <div>
                    <dt>Car arrives</dt>
                    <dd>{clock(selectedOrder.arrival_min)}</dd>
                  </div>
                  <div>
                    <dt>Promised by</dt>
                    <dd>{clock(selectedOrder.promised_min)}</dd>
                  </div>
                  {(() => {
                    const p = planStatus(ops, selectedOrder.ro_id);
                    return p ? (
                      <div className="repair-order-detail-wide">
                        <dt>Today’s plan</dt>
                        <dd>
                          {p.text}
                          {p.sub ? ` · ${p.sub}` : ""}
                        </dd>
                      </div>
                    ) : null;
                  })()}
                  <div className="repair-order-detail-wide">
                    <dt>Required bay types</dt>
                    <dd>
                      {selectedOrder.bay_types.length > 0
                        ? selectedOrder.bay_types.join(", ")
                        : "None listed"}
                    </dd>
                  </div>
                  <div className="repair-order-detail-wide">
                    <dt>Reason</dt>
                    <dd>{selectedOrder.reason}</dd>
                  </div>
                </dl>

                <div className="repair-order-required-parts">
                  <span className="repair-order-detail-label">
                    REQUIRED PARTS
                  </span>
                  {selectedOrder.required_parts.length === 0 ? (
                    <p>No required parts listed.</p>
                  ) : (
                    <ul>
                      {selectedOrder.required_parts.map((part) => (
                        <li key={part.part_id}>
                          <span>
                            <strong>{part.name}</strong>
                            <small>{part.part_id}</small>
                          </span>
                          <span>×{part.qty}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </aside>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default RepairOrders;
