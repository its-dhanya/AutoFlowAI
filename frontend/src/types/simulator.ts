import type { RepairOrderApiPart } from "./repairOrders";

export interface SimulatorStatus {
  running: boolean;
  interval_seconds: number;
  generated_count: number;
  failure_count: number;
  last_order_id: string | null;
}

export interface LiveOrderResponse {
  created: boolean;
  ro_id: string;
  dealer_id: string;
  vehicle_id: string;
  job: string;
  skill: string;
  duration_min: number;
  bay_types: string[];
  urgency_1to3: number;
  reason: string;
  date: string;
  arrival_min: number;
  promised_min: number;
  required_parts: RepairOrderApiPart[];
}

export interface SimulatorStartRequest {
  interval_seconds?: number | null;
}
