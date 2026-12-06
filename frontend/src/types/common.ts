export interface Vehicle {
  /** Present on orders from /api/state. */
  id?: string;
  make: string;
  model: string;
  year: number;
}

export type TimeWindow = [start: number, end: number];

export type InterchangeRule = [
  requiredPart: string,
  candidatePart: string,
  approved: boolean,
];
