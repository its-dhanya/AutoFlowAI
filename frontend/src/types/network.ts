export type NetworkStatus = "no_supply" | "contested" | "partial" | "covered";

export interface NetworkDealer {
  id: string;
  name: string;
  orders: number;
  blocked: number;
  short_parts: number;
}

export interface NetworkPart {
  part: string;
  name: string;
  need: number;
  spare: number;
  recipients: { dealer: string; short: number }[];
  donors: { dealer: string; name: string; spare: number }[];
  status: NetworkStatus;
}

export interface NetworkResponse {
  day: number;
  date: string | null;
  dealers: NetworkDealer[];
  parts: NetworkPart[];
  totals: { blocked: number; parts: number } & Record<NetworkStatus, number>;
}
