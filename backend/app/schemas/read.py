from datetime import date

from pydantic import BaseModel, ConfigDict


class ValidationErrorDetail(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class ApiErrorResponse(BaseModel):
    detail: str | list[ValidationErrorDetail]
    code: str


class HistoricalKpis(BaseModel):
    orders: int
    on_time_orders: int
    late_orders: int
    on_time_rate_pct: float | None
    average_turnaround_min: float | None
    total_lateness_min: int


class RepairOrderCounts(BaseModel):
    total: int
    urgency_1: int
    urgency_2: int
    urgency_3: int


class InventorySummary(BaseModel):
    inventory_rows: int
    low_stock_rows: int
    out_of_stock_rows: int


class ResourceSummary(BaseModel):
    technicians: int
    technicians_with_upcoming_absence_disruptions: int
    bays: int
    upcoming_disruptions: int


class DashboardResponse(BaseModel):
    dealer_id: str
    dealer_name: str
    repair_orders: RepairOrderCounts
    inventory: InventorySummary
    resources: ResourceSummary
    historical: HistoricalKpis
    technician_utilization_pct: float | None
    bay_utilization_pct: float | None
    kpi_notes: list[str]


class VehicleResponse(BaseModel):
    vehicle_id: str
    make: str
    model: str
    year: int
    mileage_km: int


class RequiredPartResponse(BaseModel):
    part_id: str
    name: str
    qty: int


class RepairOrderItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ro_id: str
    dealer_id: str
    vehicle: VehicleResponse
    job: str
    skill: str
    duration_min: int
    bay_types: list[str]
    urgency_1to3: int
    reason: str
    day_index: int
    date: date
    arrival_min: int
    promised_min: int
    required_parts: list[RequiredPartResponse]


class Pagination(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class RepairOrdersResponse(BaseModel):
    items: list[RepairOrderItem]
    pagination: Pagination


class InventoryItemResponse(BaseModel):
    location_id: str
    dealer_name: str
    part_id: str
    part_name: str
    unit_price_inr: int
    on_hand: int
    reserved: int
    damaged: int
    reorder_point: int
    available: int


class InventoryResponse(BaseModel):
    items: list[InventoryItemResponse]


class PartOfferResponse(BaseModel):
    dealer: str
    dealer_name: str
    part: str
    alt: bool
    avail: int
    unit_price: int
    fee: int
    eta: int
    delay: int
    rel: float
    km: int


class RejectedPartOfferResponse(BaseModel):
    dealer: str
    part: str
    reason: str


class PartSearchResponse(BaseModel):
    offers: list[PartOfferResponse]
    rejected: list[RejectedPartOfferResponse]
