from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header
from sqlalchemy.orm import Session

from ...db.connection import get_db
from ...schemas.simulator import LiveOrderResponse, SimulatorStartRequest
from ...simulator.service import BackgroundSimulator, create_live_order


router = APIRouter(prefix="/api/simulator", tags=["simulator"])
background_simulator = BackgroundSimulator()


@router.post("/orders", response_model=LiveOrderResponse)
def generate_one_order(
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=128),
    ],
    session: Session = Depends(get_db),
) -> LiveOrderResponse:
    result = create_live_order(session, idempotency_key=idempotency_key)
    order = result.order
    return LiveOrderResponse(
        created=result.created,
        ro_id=order.ro_id,
        dealer_id=order.dealer_id,
        vehicle_id=order.vehicle_id,
        job=order.job,
        skill=order.skill,
        duration_min=order.duration_min,
        bay_types=order.bay_types.split("|"),
        urgency_1to3=order.urgency_1to3,
        reason=order.reason,
        date=order.date,
        arrival_min=order.arrival_min,
        promised_min=order.promised_min,
        required_parts=[
            {"part_id": line.part_id, "name": line.part.name, "qty": line.qty}
            for line in order.required_parts
        ],
    )


@router.post("/start")
def start_simulator(
    body: Annotated[SimulatorStartRequest, Body()] = SimulatorStartRequest(),
) -> dict[str, object]:
    return background_simulator.start(body.interval_seconds)


@router.post("/pause")
def pause_simulator() -> dict[str, object]:
    return background_simulator.pause()


@router.get("/status")
def simulator_status() -> dict[str, object]:
    return background_simulator.status()
