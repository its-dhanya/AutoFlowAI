export interface ScheduleEntry {
  deferred: boolean;
  tech: string | null;
  bay: string | null;
  start: number | null;
  end: number | null;
  late: number;
  /** Deferred jobs only: why it is not on today's plan. */
  reason?: "carried_over" | "waiting_parts" | "no_qualified";
  label?: string;
}

export type Schedule = Record<string, ScheduleEntry>;

export interface SchedulerResult {
  status: string;
  optimal: boolean;
  schedule: Schedule;
  solve_ms: number;
  objective: number | null;
  bound: number | null;
  days?: number;
}

export interface KpiSnapshot {
  repair_orders: number;
  scheduled: number;
  deferred: number;
  /** Of the deferred: ready but past closing time (a normal carry-over). */
  carried_over?: number;
  /** Of the deferred: no source for a needed part. */
  waiting_parts?: number;
  on_time: number;
  late_orders: number;
  total_lateness_min: number;
  weighted_lateness: number;
  avg_turnaround_min: number | null;
  avg_parts_wait_min: number;
  tech_utilization_pct: number;
  bay_utilization_pct: number;
  sourcing_cost: number;
  recovery_time_ms: number;
}
