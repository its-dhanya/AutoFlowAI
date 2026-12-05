import type { DisruptionChange } from "./recovery";

export interface ScenarioInfo {
  id: string;
  title: string;
  blurb: string;
}

export interface ScenarioKpis {
  scheduled: number;
  repair_orders: number;
  on_time: number;
  late_orders: number;
  weighted_lateness: number;
  avg_parts_wait_min: number;
  tech_utilization_pct: number;
  bay_utilization_pct: number;
  sourcing_cost: number;
}

export interface ScenarioStep {
  title: string;
  detail: string;
  at_s: number;
  before?: ScenarioKpis;
  after?: ScenarioKpis;
  changes?: DisruptionChange[];
}

export interface ScenarioCheck {
  label: string;
  ok: boolean;
  detail: string;
}

export interface ScenarioRun {
  id: string;
  title: string;
  steps: ScenarioStep[];
  checks: ScenarioCheck[];
  summary: string;
  passed: boolean;
  seconds: number;
}
