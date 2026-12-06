import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Download,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Search,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useOperationsState } from "../hooks/useOperationsState";
import { api } from "../services/api";
import type { DashboardState } from "../types/dashboard";
import { clock } from "../utils/ops";
import type {
  RepairOrderApiItem,
  RepairOrdersResponse,
} from "../types/repairOrders";
import { LoadingBars } from "../components/ui/Loading";
import { askAssistant } from "../components/assistant/ask";

type StatusKey = "all" | "attention" | "scheduled" | "late" | "waiting" | "carried";
type SortKey = "ro_id" | "urgency" | "date" | "duration";

/** Coarse plan status of an order on today's floor (null when the planner is not covering it). */
function statusKey(ops: DashboardState, id: string): Exclude<StatusKey, "all" | "attention"> | null {
  const e = ops.schedule[id];
  if (e && !e.deferred && e.start !== null) return e.late ? "late" : "scheduled";
  if (!ops.approved && ops.shortages.blocked.includes(id)) return "waiting";
  if (e?.deferred) return e.reason === "carried_over" ? "carried" : "waiting";
  return null;
}

/** A floor order in the same shape the repair-orders API returns, so one table can show either. */
function fromFloor(ops: DashboardState, r: DashboardState["ros"][number]): RepairOrderApiItem {
  return {
    ro_id: r.id,
    dealer_id: ops.source?.dealer ?? ops.home,
    vehicle: { vehicle_id: r.vehicle.id ?? r.customer, make: r.vehicle.make, model: r.vehicle.model, year: r.vehicle.year, mileage_km: 0 },
    job: r.job,
    skill: r.skill,
    duration_min: r.duration,
    bay_types: r.bay_types,
    urgency_1to3: r.urgency,
    reason: r.reason ?? "",
    day_index: ops.source?.day ?? 0,
    date: ops.source?.date ?? "",
    arrival_min: r.arrival ?? 0,
    promised_min: r.promised,
    required_parts: r.parts.map((x) => ({ part_id: x.part, name: ops.parts[x.part]?.name ?? x.part, qty: x.qty })),
  };
}

/** Where one required part comes from for one order. */
function partSource(ops: DashboardState | null, roId: string, partId: string) {
  if (!ops || !ops.ros.some((r) => r.id === roId)) return null;
  const short = ops.shortages.per_ro[roId]?.find((x) => x.part === partId && x.short > 0);
  if (!short) return { tone: "good", text: "In stock at this dealer" };
  const res = ops.approved?.sourcing.find((x) => x.part === partId);
  if (res && res.feasible) {
    return { tone: "good", text: `Sourced from ${res.lines.map((l) => `${l.dealer} (arrives ${clock(l.eta)})`).join(", ")}` };
  }
  return { tone: "bad", text: ops.approved ? "No source found" : "Short here, needs a recovery plan" };
}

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
  const [params] = useSearchParams();
  const initialQuery = params.get("q") ?? "";
  const [statusFilter, setStatusFilter] = useState<StatusKey>("all");
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 } | null>(null);
  const [day, setDay] = useState<number | undefined>(0);
  const [, setDealerInput] = useState(INITIAL_DEALER_ID);
  const [dealerId, setDealerId] = useState(INITIAL_DEALER_ID);
  const [searchText, setSearchText] = useState(initialQuery);
  const [debouncedSearch, setDebouncedSearch] = useState(initialQuery);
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

  // Plan status is only known for the dealer and day the recovery planner is working on.
  const plannable = !!ops && (ops.source?.dealer ?? ops.home) === dealerId && (day === undefined || day === (ops.source?.day ?? 0));
  const counts = useMemo(() => {
    const c = { scheduled: 0, late: 0, waiting: 0, carried: 0, attention: 0 };
    if (!ops) return c;
    for (const r of ops.ros) {
      const k = statusKey(ops, r.id);
      if (k) c[k] += 1;
      if (r.urgency === 3 && (k === "late" || k === "waiting" || k === "carried")) c.attention += 1;
    }
    return c;
  }, [ops]);
  const useStatus = statusFilter !== "all" && plannable;
  const statusRows = useMemo(() => {
    if (!useStatus || !ops) return [];
    const needle = debouncedSearch.toLowerCase();
    return ops.ros
      .filter((r) => {
        const k = statusKey(ops, r.id);
        const ok = statusFilter === "attention" ? r.urgency === 3 && (k === "late" || k === "waiting" || k === "carried") : k === statusFilter;
        return (
          ok &&
          (urgency === undefined || r.urgency === urgency) &&
          (!needle || `${r.id} ${r.job} ${r.reason ?? ""} ${r.vehicle.make} ${r.vehicle.model}`.toLowerCase().includes(needle))
        );
      })
      .sort((a, b) => a.promised - b.promised)
      .map((r) => fromFloor(ops, r));
  }, [useStatus, ops, statusFilter, urgency, debouncedSearch]);
  const total = useStatus ? statusRows.length : data?.pagination.total ?? 0;
  const totalPages = useStatus ? Math.max(1, Math.ceil(total / pageSize)) : data?.pagination.total_pages ?? 1;
  const hasData = useStatus || !!data;
  const rows = useMemo(() => {
    const base = useStatus ? statusRows.slice((page - 1) * pageSize, page * pageSize) : data?.items ?? [];
    if (!sort) return base;
    const val = (o: RepairOrderApiItem) =>
      sort.key === "ro_id" ? o.ro_id : sort.key === "urgency" ? o.urgency_1to3 : sort.key === "date" ? o.date : o.duration_min;
    return [...base].sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * sort.dir);
  }, [useStatus, statusRows, data, page, pageSize, sort]);
  const selectedOrder = rows.find((order) => order.ro_id === selectedOrderId) ?? rows[0] ?? null;
  const firstResult = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const lastResult = Math.min(page * pageSize, total);

  const pickStatus = (k: StatusKey) => {
    setStatusFilter(k);
    setPage(1);
    setSelectedOrderId(null);
  };
  const toggleSort = (key: SortKey) =>
    setSort((cur) => (cur?.key !== key ? { key, dir: 1 } : cur.dir === 1 ? { key, dir: -1 } : null));
  const sortMark = (key: SortKey) =>
    sort?.key === key ? sort.dir === 1 ? <ArrowUp size={12} aria-hidden="true" /> : <ArrowDown size={12} aria-hidden="true" /> : null;
  const exportCsv = () => {
    const esc = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`;
    const head = ["RO", "Vehicle", "Job", "Skill", "Urgency", "Date", "Duration (min)", "Plan", "Parts"];
    const lines = rows.map((o) => {
      const p = planStatus(ops, o.ro_id);
      return [o.ro_id, `${o.vehicle.year} ${o.vehicle.make} ${o.vehicle.model}`, o.job, o.skill, o.urgency_1to3, o.date, o.duration_min, p ? p.text : "", o.required_parts.map((x) => `${x.part_id}x${x.qty}`).join(" ")].map(esc).join(",");
    });
    const url = URL.createObjectURL(new Blob([[head.map(esc).join(","), ...lines].join("\n")], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `repair-orders-${dealerId}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="repair-orders-page">
      <div className="repair-orders-heading">
        <div>
          <span className="page-eyebrow">WORKSHOP RECORDS</span>
          <p>Every repair order for dealer {dealerId}.</p>
        </div>
        {hasData && (
          <span className="repair-orders-total">
            {formatCount(total)} orders
          </span>
        )}
      </div>

      <div className="repair-orders-toolbar">
        <label className="repair-order-field">
          Dealer
          <select
            value={dealerId}
            onChange={(event) => {
              setDealerInput(event.target.value);
              setState({ status: "loading" });
              setPage(1);
              setSelectedOrderId(null);
              setDealerId(event.target.value);
              setRequestVersion((version) => version + 1);
            }}
          >
            {["D1", "D2", "D3", "D4", "D5"].map((id) => (
              <option key={id} value={id}>{id}</option>
            ))}
          </select>
        </label>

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

      <div className="ro-chips" role="tablist" aria-label="Urgency">
        {([["", "All orders"], ["3", "Urgent · 3"], ["2", "Medium · 2"], ["1", "Routine · 1"]] as const).map(([v, label]) => (
          <button
            key={v || "all"}
            type="button"
            role="tab"
            aria-selected={(urgency ?? "") === (v ? Number(v) : "")}
            className={`ro-chip ro-chip-${v || "all"}${(urgency ?? "") === (v ? Number(v) : "") ? " ro-chip-on" : ""}`}
            onClick={() => handleUrgencyChange(v)}
          >
            {label}
          </button>
        ))}
        {hasData && <span className="ro-chip-count">{formatCount(total)} shown</span>}
        {hasData && rows.length > 0 && (
          <button type="button" className="ro-export" onClick={exportCsv}>
            <Download size={14} aria-hidden="true" /> Export CSV
          </button>
        )}
      </div>

      {plannable ? (
        <div className="ro-status" role="tablist" aria-label="Plan status">
          {([
            ["all", "All", null],
            ["attention", "Needs attention", counts.attention],
            ["scheduled", "Scheduled on time", counts.scheduled],
            ["late", "Late", counts.late],
            ["waiting", "Waiting on parts", counts.waiting],
            ["carried", "Carried to tomorrow", counts.carried],
          ] as const).map(([k, label, n]) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={statusFilter === k}
              className={`ro-stat ro-stat-${k}${statusFilter === k ? " ro-stat-on" : ""}`}
              onClick={() => pickStatus(k)}
            >
              {n !== null && <b>{formatCount(n)}</b>}
              <span>{label}</span>
            </button>
          ))}
        </div>
      ) : (
        ops && <p className="rc-muted ro-status-note">Plan status shows for the dealer and day the Recovery Center is planning ({ops.source?.dealer ?? ops.home}, day {ops.source?.day ?? 0}).</p>
      )}

      {!useStatus && state.status === "loading" && (
        <section className="repair-orders-state"><LoadingBars label="Loading repair orders…" rows={7} /></section>
      )}

      {!useStatus && state.status === "error" && (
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

      {hasData && rows.length === 0 && !(!useStatus && state.status === "loading") && (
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

      {hasData && rows.length > 0 && (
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
                      <th scope="col"><button type="button" className="ro-sort" onClick={() => toggleSort("ro_id")}>RO ID{sortMark("ro_id")}</button></th>
                      <th scope="col">Vehicle</th>
                      <th scope="col">Job / skill</th>
                      <th scope="col"><button type="button" className="ro-sort" onClick={() => toggleSort("urgency")}>Urgency{sortMark("urgency")}</button></th>
                      <th scope="col"><button type="button" className="ro-sort" onClick={() => toggleSort("date")}>Date{sortMark("date")}</button></th>
                      <th scope="col"><button type="button" className="ro-sort" onClick={() => toggleSort("duration")}>Duration{sortMark("duration")}</button></th>
                      <th scope="col">Plan</th>
                      <th scope="col">Required parts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((order) => (
                      <tr
                        className={`${
                          selectedOrder?.ro_id === order.ro_id
                            ? "repair-order-row repair-order-row-selected"
                            : "repair-order-row"
                        } ro-u${order.urgency_1to3}`}
                        onClick={() => setSelectedOrderId(order.ro_id)}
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
                    Page {page} of {totalPages}
                  </span>
                  <button
                    aria-label="Next page"
                    className="dashboard-button"
                    disabled={page >= totalPages}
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
                            <small>
                              <Link to={`/parts-intelligence?part=${encodeURIComponent(part.part_id)}`}>{part.part_id}</Link>
                            </small>
                            {(() => {
                              const src = partSource(ops, selectedOrder.ro_id, part.part_id);
                              return src ? <small className={`ro-src ro-src-${src.tone}`}>{src.text}</small> : null;
                            })()}
                          </span>
                          <span>×{part.qty}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <div className="ro-links">
                  <button type="button" className="ro-goto" onClick={() => askAssistant(`Why is ${selectedOrder.ro_id} scheduled where it is, and where do its parts come from?`)}>Ask the assistant why</button>
                  <Link className="ro-goto" to="/recovery-center">Open in Recovery Center</Link>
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
