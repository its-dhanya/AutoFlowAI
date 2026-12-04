import {
  AlertTriangle,
  CheckCircle2,
  CirclePause,
  CirclePlay,
  Clock3,
  LoaderCircle,
  Plus,
  RefreshCw,
} from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../../services/api";
import type {
  LiveOrderResponse,
  SimulatorStatus,
} from "../../types/simulator";

type SimulatorState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "success"; data: SimulatorStatus };

type SimulatorAction = "start" | "pause" | "generate";

interface LiveDataSimulatorProps {
  lastRefreshedAt: string | null;
  onRefreshDb: (generatedOrder: {
    dealerId: string;
    roId: string;
  }) => Promise<void>;
}

function getErrorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function formatTimestamp(value: string | null) {
  if (!value) return "Not refreshed yet";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "medium",
      });
}

function LiveDataSimulator({
  lastRefreshedAt,
  onRefreshDb,
}: LiveDataSimulatorProps) {
  const [simulatorState, setSimulatorState] =
    useState<SimulatorState>({ status: "loading" });
  const [busyAction, setBusyAction] = useState<SimulatorAction | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [oneOffOrderId, setOneOffOrderId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api
      .getSimulatorStatus(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setSimulatorState({ status: "success", data });
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setSimulatorState({
            status: "error",
            message: getErrorMessage(
              error,
              "Simulator status could not be loaded.",
            ),
          });
        }
      });

    return () => controller.abort();
  }, []);

  const refreshStatus = async () => {
    try {
      const data = await api.getSimulatorStatus();
      setSimulatorState({ status: "success", data });
      setRefreshError(null);
    } catch (error: unknown) {
      setRefreshError(
        getErrorMessage(error, "Simulator status could not be refreshed."),
      );
    }
  };

  const runAction = async (action: SimulatorAction) => {
    if (busyAction !== null) return;
    setBusyAction(action);
    setActionError(null);
    setRefreshError(null);
    setActionMessage(null);

    try {
      if (action === "start") {
        const status = await api.startSimulator();
        setSimulatorState({ status: "success", data: status });
        setActionMessage("Live generation started.");
        await refreshStatus();
      } else if (action === "pause") {
        const status = await api.pauseSimulator();
        setSimulatorState({ status: "success", data: status });
        setActionMessage("Live generation paused.");
        await refreshStatus();
      } else {
        const order: LiveOrderResponse = await api.generateOneOrder();
        setOneOffOrderId(order.ro_id);
        setActionMessage(
          order.created
            ? `Generated ${order.ro_id} for dealer ${order.dealer_id}.`
            : `${order.ro_id} already exists; no duplicate was created.`,
        );
        await refreshStatus();
        try {
          await onRefreshDb({ dealerId: order.dealer_id, roId: order.ro_id });
        } catch (error: unknown) {
          setRefreshError(
            getErrorMessage(error, "Fresh database data could not be loaded."),
          );
        }
      }
    } catch (error: unknown) {
      setActionError(
        getErrorMessage(error, "The simulator operation could not be completed."),
      );
    } finally {
      setBusyAction(null);
    }
  };

  const running =
    simulatorState.status === "success" && simulatorState.data.running;
  const statusData =
    simulatorState.status === "success" ? simulatorState.data : null;

  return (
    <section
      className="live-simulator-panel"
      aria-labelledby="live-simulator-heading"
    >
      <div className="live-simulator-heading">
        <div>
          <span className="dashboard-panel-eyebrow">LIVE DATA</span>
          <h2 id="live-simulator-heading">Repair Order Simulator</h2>
          <p>Generate live repair orders using the existing database records.</p>
        </div>
        {simulatorState.status === "loading" ? (
          <span className="live-simulator-state live-simulator-state-loading">
            <LoaderCircle
              className="dashboard-spinner"
              size={15}
              aria-hidden="true"
            />
            Loading
          </span>
        ) : simulatorState.status === "error" ? (
          <span className="live-simulator-state live-simulator-state-unknown">
            Status unavailable
          </span>
        ) : (
          <span
            className={
              running
                ? "live-simulator-state live-simulator-state-running"
                : "live-simulator-state live-simulator-state-paused"
            }
            role="status"
          >
            <span aria-hidden="true" />
            {running ? "Active" : "Paused"}
          </span>
        )}
      </div>

      <div className="live-simulator-content">
        <div className="live-simulator-facts">
          <div>
            <span>Generation interval</span>
            <strong>
              {statusData
                ? `${statusData.interval_seconds.toLocaleString()} seconds`
                : "Unavailable"}
            </strong>
          </div>
          <div>
            <span>Orders generated this run</span>
            <strong>
              {statusData
                ? statusData.generated_count.toLocaleString()
                : "Unavailable"}
            </strong>
          </div>
          <div>
            <span>Last generated order</span>
            <strong className="live-simulator-order-id">
              {oneOffOrderId ?? statusData?.last_order_id ?? "None reported"}
            </strong>
          </div>
          <div>
            <span>Last DB refresh</span>
            <strong>{formatTimestamp(lastRefreshedAt)}</strong>
          </div>
        </div>

        <div className="live-simulator-actions">
          <button
            className="dashboard-button live-simulator-start"
            disabled={
              busyAction !== null ||
              simulatorState.status !== "success" ||
              running
            }
            onClick={() => void runAction("start")}
            type="button"
          >
            {busyAction === "start" ? (
              <LoaderCircle
                className="dashboard-spinner"
                size={15}
                aria-hidden="true"
              />
            ) : (
              <CirclePlay size={15} aria-hidden="true" />
            )}
            Start
          </button>
          <button
            className="dashboard-button live-simulator-pause"
            disabled={
              busyAction !== null ||
              simulatorState.status !== "success" ||
              !running
            }
            onClick={() => void runAction("pause")}
            type="button"
          >
            {busyAction === "pause" ? (
              <LoaderCircle
                className="dashboard-spinner"
                size={15}
                aria-hidden="true"
              />
            ) : (
              <CirclePause size={15} aria-hidden="true" />
            )}
            Pause
          </button>
          <button
            className="dashboard-button live-simulator-generate"
            disabled={busyAction !== null}
            onClick={() => void runAction("generate")}
            type="button"
          >
            {busyAction === "generate" ? (
              <LoaderCircle
                className="dashboard-spinner"
                size={15}
                aria-hidden="true"
              />
            ) : (
              <Plus size={15} aria-hidden="true" />
            )}
            Generate One
          </button>
        </div>
      </div>

      <div className="live-simulator-footer">
        <span className="live-simulator-refresh-time">
          <Clock3 size={14} aria-hidden="true" />
          Refreshed {formatTimestamp(lastRefreshedAt)}
        </span>
        {simulatorState.status === "error" && (
          <>
            <span className="live-simulator-error" role="alert">
              <AlertTriangle size={15} aria-hidden="true" />
              {simulatorState.message}
            </span>
            <button
              className="dashboard-button live-simulator-retry"
              disabled={busyAction !== null}
              onClick={() => void refreshStatus()}
              type="button"
            >
              <RefreshCw size={14} aria-hidden="true" />
              Retry status
            </button>
          </>
        )}
        {actionError && (
          <span className="live-simulator-error" role="alert">
            <AlertTriangle size={15} aria-hidden="true" />
            {actionError}
          </span>
        )}
        {refreshError && (
          <span className="live-simulator-error" role="alert">
            <AlertTriangle size={15} aria-hidden="true" />
            {refreshError}
          </span>
        )}
        {actionMessage && !actionError && (
          <span className="live-simulator-success" role="status">
            <CheckCircle2 size={15} aria-hidden="true" />
            {actionMessage}
          </span>
        )}
      </div>
    </section>
  );
}

export default LiveDataSimulator;
