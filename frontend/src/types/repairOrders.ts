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
  /** Minutes after 08:00 the car is at the dealer (dataset orders). */
  arrival?: number;
  /** Written by the live simulator. */
  live?: boolean;
  reason?: string | null;
}

export interface RepairOrderApiVehicle {
  vehicle_id: string;
  make: string;
  model: string;
  year: number;
  mileage_km: number;
}

export interface RepairOrderApiPart {
  part_id: string;
  name: string;
  qty: number;
}

export interface RepairOrderApiItem {
  ro_id: string;
  dealer_id: string;
  vehicle: RepairOrderApiVehicle;
  job: string;
  skill: string;
  duration_min: number;
  bay_types: string[];
  urgency_1to3: number;
  reason: string;
  day_index: number;
  date: string;
  arrival_min: number;
  promised_min: number;
  required_parts: RepairOrderApiPart[];
}

export interface RepairOrdersPagination {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

export interface RepairOrdersResponse {
  items: RepairOrderApiItem[];
  pagination: RepairOrdersPagination;
}

export interface RepairOrdersQuery {
  dealer_id: string;
  page: number;
  page_size: number;
  urgency?: number;
  q?: string;
  day_index?: number;
}

export type RepairOrderStatus = "ready" | "blocked" | "recovering";
