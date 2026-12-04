import type { Vehicle } from "./common";

export interface RepairOrderPart {
  part: string;
  qty: number;
}

/**
 * Mirrors each item in /api/state. The backend returns status separately in
 * DashboardState.status rather than embedding it in the repair order.
 */
export interface RepairOrder {
  id: string;
  customer: string;
  vehicle: Vehicle;
  job: string;
  parts: RepairOrderPart[];
  duration: number;
  skill: string;
  bay_types: string[];
  promised: number;
  urgency: number;
}

export type RepairOrderStatus = "ready" | "blocked" | "recovering";
