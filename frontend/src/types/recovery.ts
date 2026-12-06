import type { Vehicle } from "./common";
import type {
  PartOffer,
  RejectedPartOffer,
} from "./inventory";
import type { KpiSnapshot, Schedule, SchedulerResult } from "./scheduling";

export type RecoveryPolicy = "fastest" | "cheapest" | "balanced";

export interface SourcingWeights {
  eta: number;
  cost: number;
  rel: number;
}

export type PolicyWeights = Partial<
  Record<RecoveryPolicy, Partial<SourcingWeights>>
>;

export interface ShortageRepairOrder {
  ro: string;
  short: number;
}

export interface ShortageGroup {
  part: string;
  short_qty: number;
  ros: ShortageRepairOrder[];
  severity: "critical" | "high" | "medium";
  shared: boolean;
  max_urgency: number;
  min_slack: number;
  local_available: number;
  vehicles: Vehicle[];
}

export interface PerRepairOrderShortage {
  part: string;
  need: number;
  covered: number;
  short: number;
}

export interface LowStockPart {
  part: string;
  available: number;
  reorder_level: number;
}

export interface ShortageReport {
  groups: ShortageGroup[];
  per_ro: Record<string, PerRepairOrderShortage[]>;
  blocked: string[];
  low_stock: LowStockPart[];
}

export interface SourcingMetrics {
  cost: number;
  max_eta: number;
  mean_eta: number;
  min_rel: number;
}

export interface SourcingLine extends PartOffer {
  qty: number;
}

export interface SourcingAllocation {
  ro: string;
  eta: number;
  dealer: string;
  part: string;
}

export interface SourcingAlternative {
  lines: [dealer: string, part: string, qty: number][];
  cost: number;
  max_eta: number;
  mean_eta: number;
  min_rel: number;
  score: number;
}

export interface FeasibleSourcingResult {
  part: string;
  feasible: true;
  need: number;
  policy: RecoveryPolicy;
  weights: SourcingWeights;
  lines: SourcingLine[];
  metrics: SourcingMetrics;
  score: number;
  alloc: SourcingAllocation[];
  rejected: RejectedPartOffer[];
  alternatives: SourcingAlternative[];
}

export interface InfeasibleSourcingResult {
  part: string;
  feasible: false;
  need: number;
  lines: [];
  rejected: RejectedPartOffer[];
  reason: string;
  units: [];
}

export type SourcingResult =
  | FeasibleSourcingResult
  | InfeasibleSourcingResult;

export interface PlanVerification {
  verified: boolean;
  rules_checked: number;
  failed: string[];
  ms?: number;
  engine?: string;
}

export interface SourcingOptionCost {
  parts_rs: number;
  lateness_pts: number;
  lateness_rs: number;
  total_rs: number;
  deferred?: number;
}

/** How the Best trade-off plan chose its sources (schedule-aware sourcing). */
export interface SourcingDecision {
  rs_per_weighted_late_min: number;
  chosen: SourcingOptionCost;
  options_evaluated: number;
  search: "exhaustive" | "local";
  versus: Partial<Record<"fastest" | "cheapest", SourcingOptionCost>>;
  /** Source mixes no other evaluated mix beats (quick estimates), for the price-of-lateness slider. */
  frontier?: { parts_rs: number; lateness_pts: number; deferred: number; dealers: string[] }[];
  ms: number;
}

export interface RecoveryPolicyPlan {
  policy: RecoveryPolicy;
  sourcing: SourcingResult[];
  ready: Record<string, number | null>;
  schedule: Schedule;
  solver: SchedulerResult;
  violations: string[];
  kpis: KpiSnapshot;
  explanations: string[];
  verification?: PlanVerification;
  sourcing_decision?: SourcingDecision;
}

export type RecoveryPlanProposal = Omit<
  RecoveryPolicyPlan,
  "explanations"
>;

export interface BaselineSourcingLine {
  dealer: string;
  part: string;
  qty: number;
}

export interface BaselinePlan {
  policy: "baseline";
  lines: BaselineSourcingLine[];
  ready: Record<string, number | null>;
  schedule: Schedule;
  violations: string[];
  kpis: KpiSnapshot;
}

export interface RecoveryPlanResponse {
  shortages: ShortageReport;
  plans: Record<RecoveryPolicy, RecoveryPolicyPlan>;
  baseline: BaselinePlan;
}

export interface RecoveryApproval {
  policy: RecoveryPolicy;
  sourcing: SourcingResult[];
  ready: Record<string, number | null>;
  kpis: KpiSnapshot;
}

export interface DisruptionChange {
  ro: string;
  late_before: number;
  late_after: number;
  diff: Record<
    string,
    [string | number | boolean | null, string | number | boolean | null]
  >;
}

export type SourcingTuple = [
  dealer: string,
  part: string,
  qty: number,
  eta: number,
];

export interface DisruptionResponse {
  description: string;
  policy: RecoveryPolicy;
  previous_sourcing: SourcingTuple[];
  new_sourcing: SourcingTuple[];
  changes: DisruptionChange[];
  proposal: RecoveryPlanProposal;
  violations: string[];
  affected_ros: string[];
}
