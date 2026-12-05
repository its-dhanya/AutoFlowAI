import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import type { DashboardState } from "../types/dashboard";

type OpsState =
  | { status: "loading"; data: DashboardState | null }
  | { status: "success"; data: DashboardState }
  | { status: "error"; data: DashboardState | null; message: string };

/**
 * Today's floor from the recovery planner (/api/state): orders, shortages, the
 * approved schedule, events. Polls so live simulator orders show up.
 */
export function useOperationsState(pollMs = 10000) {
  const [state, setState] = useState<OpsState>({ status: "loading", data: null });
  const last = useRef<DashboardState | null>(null);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await api.getDashboardState(signal);
      last.current = data;
      setState({ status: "success", data });
      return data;
    } catch (error: unknown) {
      if (signal?.aborted) return null;
      setState({
        status: "error",
        data: last.current,
        message: error instanceof Error ? error.message : "Floor state could not be loaded.",
      });
      return null;
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const first = window.setTimeout(() => void refresh(controller.signal), 0);
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, pollMs);
    return () => {
      controller.abort();
      window.clearTimeout(first);
      window.clearInterval(timer);
    };
  }, [refresh, pollMs]);

  return { state, refresh };
}
