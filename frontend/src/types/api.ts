import type { PolicyWeights, RecoveryPolicy } from "./recovery";

export interface PlanRecoveryRequest {
  weights?: PolicyWeights;
}

export interface ApproveRecoveryRequest extends PlanRecoveryRequest {
  policy: RecoveryPolicy;
}

export type DisruptionKind =
  | "transfer_delay"
  | "part_unavailable"
  | "technician_absent";

export interface DisruptionRequest {
  kind: DisruptionKind;
  dealer?: string | null;
  part?: string | null;
  minutes?: number | null;
  tech?: string | null;
  /** FastAPI currently exposes the Pydantic field name `from_` in its JSON body. */
  from_?: number | null;
}

export interface OkResponse {
  ok: true;
  /** Approval persistence outcome; omitted by older/non-approval success endpoints. */
  durability?: "durable" | "volatile";
}

export interface ApiErrorResponse {
  detail: unknown;
}
