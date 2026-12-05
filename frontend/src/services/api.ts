import type { AssistantInfo, AssistantReply } from "../types/assistant";
import type { ScenarioInfo, ScenarioRun } from "../types/scenarios";
import type {
  ApproveRecoveryRequest,
  DisruptionRequest,
  OkResponse,
  PlanRecoveryRequest,
} from "../types/api";
import type {
  DashboardResponse,
  DashboardState,
  TrendsResponse,
} from "../types/dashboard";
import type {
  InventoryApiResponse,
  PartSearchResponse,
} from "../types/inventory";
import type {
  RepairOrdersQuery,
  RepairOrdersResponse,
} from "../types/repairOrders";
import type {
  DisruptionResponse,
  RecoveryPlanResponse,
} from "../types/recovery";
import type {
  LiveOrderResponse,
  SimulatorStartRequest,
  SimulatorStatus,
} from "../types/simulator";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    const details = await response.text();
    const message = `API request failed (${response.status} ${response.statusText})`;
    throw new Error(details ? `${message}: ${details}` : message);
  }

  return (await response.json()) as T;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
}

/**
 * Wrappers match existing FastAPI routes. No request is made unless a method
 * is called.
 */
export const api = {
  getDashboardState: (signal?: AbortSignal) =>
    request<DashboardState>("/api/state", { signal, cache: "no-store" }),

  getTrends: (dealerId: string, days = 30, signal?: AbortSignal) => {
    const query = new URLSearchParams({ dealer_id: dealerId, days: String(days) });
    return request<TrendsResponse>(`/api/analytics/trends?${query}`, { signal });
  },

  getDashboard: (dealerId: string, signal?: AbortSignal) => {
    const query = new URLSearchParams({ dealer_id: dealerId });
    return request<DashboardResponse>(`/api/dashboard?${query}`, {
      signal,
      cache: "no-store",
    });
  },

  getRepairOrders: (filters: RepairOrdersQuery, signal?: AbortSignal) => {
    const query = new URLSearchParams({
      dealer_id: filters.dealer_id,
      page: String(filters.page),
      page_size: String(filters.page_size),
    });
    if (filters.urgency !== undefined) {
      query.set("urgency", String(filters.urgency));
    }
    if (filters.q) query.set("q", filters.q);
    if (filters.day_index !== undefined) {
      query.set("day_index", String(filters.day_index));
    }
    return request<RepairOrdersResponse>(`/api/repair-orders?${query}`, {
      signal,
      cache: "no-store",
    });
  },

  getSimulatorStatus: (signal?: AbortSignal) =>
    request<SimulatorStatus>("/api/simulator/status", {
      signal,
      cache: "no-store",
    }),

  startSimulator: (body?: SimulatorStartRequest) =>
    post<SimulatorStatus>("/api/simulator/start", body),

  pauseSimulator: () => post<SimulatorStatus>("/api/simulator/pause"),

  generateOneOrder: () =>
    request<LiveOrderResponse>("/api/simulator/orders", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
    }),

  getInventory: (dealerId: string, partId?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams({ dealer_id: dealerId });
    if (partId) query.set("part_id", partId);
    return request<InventoryApiResponse>(`/api/inventory?${query}`, {
      signal,
    });
  },

  searchParts: (oem: string, ro?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams({ oem });
    if (ro) query.set("ro", ro);
    return request<PartSearchResponse>(`/api/parts/search?${query}`, {
      signal,
    });
  },

  planRecovery: (body: PlanRecoveryRequest = {}) =>
    post<RecoveryPlanResponse>("/api/recovery/plan", body),

  approveRecovery: (body: ApproveRecoveryRequest) =>
    post<OkResponse>("/api/recovery/approve", body),

  createDisruption: (body: DisruptionRequest) =>
    post<DisruptionResponse>("/api/disruption", body),

  approveDisruption: () =>
    post<OkResponse>("/api/disruption/approve"),

  getScenarios: (signal?: AbortSignal) => request<ScenarioInfo[]>("/api/scenarios", { signal }),

  runScenario: (id: string) => post<ScenarioRun>(`/api/scenarios/${id}/run`),

  getAssistantInfo: (signal?: AbortSignal) =>
    request<AssistantInfo>("/api/assistant", { signal }),

  askAssistant: (question: string, history: { role: string; content: string }[]) =>
    post<AssistantReply>("/api/assistant", { question, history }),

  reset: (dealer?: string) =>
    post<OkResponse>("/api/reset", dealer ? { dealer } : undefined),
};
