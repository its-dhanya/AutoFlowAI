import type {
  InterchangeRule,
} from "./common";
import type {
  Dealer,
  InventoryItem,
  TransferRoute,
} from "./inventory";
import type { Part } from "./parts";
import type { RepairOrder, RepairOrderStatus } from "./repairOrders";
import type {
  RecoveryApproval,
  ShortageReport,
} from "./recovery";
import type { KpiSnapshot, Schedule } from "./scheduling";
import type { Bay, Technician } from "./technicians";

export interface RecoveryHistoryEntry {
  n: number;
  policy: string;
  kpis: KpiSnapshot;
  trigger: string;
  status?: "active" | "pending_replan" | "superseded" | "released";
}

export interface DashboardHistoricalKpis {
  orders: number;
  on_time_orders: number;
  late_orders: number;
  on_time_rate_pct: number | null;
  average_turnaround_min: number | null;
  total_lateness_min: number;
}

export interface DashboardResponse {
  dealer_id: string;
  dealer_name: string;
  repair_orders: {
    total: number;
    urgency_1: number;
    urgency_2: number;
    urgency_3: number;
  };
  inventory: {
    inventory_rows: number;
    low_stock_rows: number;
    out_of_stock_rows: number;
  };
  resources: {
    technicians: number;
    technicians_with_upcoming_absence_disruptions: number;
    bays: number;
    upcoming_disruptions: number;
  };
  historical: DashboardHistoricalKpis;
  technician_utilization_pct: number | null;
  bay_utilization_pct: number | null;
  kpi_notes: string[];
}

/**
 * Mirrors the implemented GET /api/state response. Fields here are backed by
 * backend output; proposed dashboard fields are intentionally not included.
 */
export interface DashboardState {
  ros: RepairOrder[];
  techs: Record<string, Technician>;
  bays: Record<string, Bay>;
  inventory: InventoryItem[];
  shortages: ShortageReport;
  status: Record<string, RepairOrderStatus>;
  approved: RecoveryApproval | null;
  schedule: Schedule;
  schedule_is_recovery: boolean;
  pre_recovery_schedule: Schedule;
  events: string[];
  /** Timestamped activity (in memory on the backend). */
  audit?: { at: string; kind: "approved" | "disruption" | "replan"; text: string }[];
  history: RecoveryHistoryEntry[];
  pending: boolean;
  dealers: Record<string, Dealer>;
  transfer: Record<string, TransferRoute>;
  home: string;
  day_end: number;
  interchange: InterchangeRule[];
  parts: Record<string, Part>;
  kpis: KpiSnapshot;
  source?: DataSource;
  /** Live orders arrived after the plan was approved. */
  replan_needed?: boolean;
}

export interface DataSource {
  source: "demo" | "dataset" | "db";
  requested?: string;
  dealer: string;
  day: number;
  date: string | null;
  fallback_reason: string | null;
  repair_orders: number | null;
}

export interface TrendDay {
  date: string;
  orders: number;
  on_time: number;
  late: number;
  lateness_min: number;
  on_time_rate_pct: number | null;
  avg_turnaround_min: number | null;
}

export interface TrendsResponse {
  dealer_id: string;
  history: TrendDay[];
  disruptions: {
    by_type: { period: string; type: string; count: number; minutes: number }[];
    by_cause: { cause: string; count: number }[];
  };
}
