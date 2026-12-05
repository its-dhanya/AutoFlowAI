from datetime import date

from pydantic import BaseModel, Field

from .read import RequiredPartResponse


class LiveOrderResponse(BaseModel):
    created: bool
    ro_id: str
    dealer_id: str
    vehicle_id: str
    job: str
    skill: str
    duration_min: int
    bay_types: list[str]
    urgency_1to3: int
    reason: str
    date: date
    arrival_min: int
    promised_min: int
    required_parts: list[RequiredPartResponse]


class SimulatorStartRequest(BaseModel):
    interval_seconds: float | None = Field(default=None, gt=0, le=86_400)
