import type { TimeWindow } from "./common";

export interface Technician {
  name: string;
  skills: string[];
  start: number;
  end: number;
  shifts?: TimeWindow[];
  available_until?: number | null;
}

export interface Bay {
  name: string;
  type: string;
}
