export interface Dealer {
  name: string;
}

export interface TransferRoute {
  eta: number;
  fee: number;
  rel: number;
  km: number;
}

export interface InventoryRecord {
  on_hand: number;
  reserved: number;
  damaged: number;
}

export interface InventoryItem extends InventoryRecord {
  dealer: string;
  dealer_name: string;
  part: string;
  name: string;
  available: number;
}

export interface InventoryApiItem {
  location_id: string;
  dealer_name: string;
  part_id: string;
  part_name: string;
  unit_price_inr: number;
  on_hand: number;
  reserved: number;
  damaged: number;
  reorder_point: number;
  available: number;
}

export interface InventoryApiResponse {
  items: InventoryApiItem[];
}

export interface PartOffer {
  dealer: string;
  dealer_name: string;
  part: string;
  alt: boolean;
  avail: number;
  unit_price: number;
  fee: number;
  eta: number;
  delay: number;
  rel: number;
  km: number;
}

export interface RejectedPartOffer {
  dealer: string;
  part: string;
  reason: string;
}

export interface PartSearchResponse {
  offers: PartOffer[];
  rejected: RejectedPartOffer[];
}
