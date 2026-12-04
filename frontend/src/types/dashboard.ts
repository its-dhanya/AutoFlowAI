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
  history: RecoveryHistoryEntry[];
  pending: boolean;
  dealers: Record<string, Dealer>;
  transfer: Record<string, TransferRoute>;
  home: string;
  day_end: number;
  interchange: InterchangeRule[];
  parts: Record<string, Part>;
  kpis: KpiSnapshot;
}
