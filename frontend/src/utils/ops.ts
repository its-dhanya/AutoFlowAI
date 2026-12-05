import type { RecoveryPolicy } from "../types/recovery";

/** The workshop day starts at 08:00; times from the planner are minutes after that. */
export const DAY_START_HOUR = 8;

export function clock(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  const total = DAY_START_HOUR * 60 + Math.round(minutes);
  const h = Math.floor(total / 60) % 24;
  const m = total % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function rupees(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

export function count(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : value.toLocaleString("en-IN");
}

export function duration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  if (minutes < 60) return `${Math.round(minutes)} min`;
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return m ? `${h} h ${m} min` : `${h} h`;
}

export const POLICY_LABEL: Record<RecoveryPolicy, string> = {
  fastest: "Fastest recovery",
  cheapest: "Lowest cost",
  balanced: "Best trade-off",
};

export const POLICY_BLURB: Record<RecoveryPolicy, string> = {
  fastest: "Earliest-arriving sources, whatever they cost.",
  cheapest: "Cheapest sources, even if jobs wait.",
  balanced: "Sources chosen by their real cost once scheduled: parts + fees + lateness.",
};

export function errorText(error: unknown, fallback: string): string {
  if (!(error instanceof Error)) return fallback;
  const m = error.message.match(/"detail":"([^"]+)"/);
  return m ? m[1] : error.message;
}
