export type PartFitment = [
  make: string,
  model: string,
  yearFrom: number,
  yearTo: number,
];

export interface Part {
  name: string;
  price: number;
  fits: PartFitment[];
}
