from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...db.connection import get_db
from ...services import read_api
from ...schemas.read import (
    ApiErrorResponse,
    DashboardResponse,
    InventoryResponse,
    PartSearchResponse,
    RepairOrdersResponse,
)

router = APIRouter(prefix="/api")
DealerId = Annotated[str, Query(min_length=1, max_length=32, pattern=r"^\S+$")]

ERROR_RESPONSES = {
    404: {"model": ApiErrorResponse},
    422: {"model": ApiErrorResponse},
    503: {"model": ApiErrorResponse},
}


@router.get(
    "/dashboard",
    response_model=DashboardResponse,
    responses=ERROR_RESPONSES,
)
def dashboard(
    dealer_id: DealerId,
    session: Session = Depends(get_db),
) -> DashboardResponse:
    return read_api.get_dashboard(session, dealer_id)


@router.get(
    "/repair-orders",
    response_model=RepairOrdersResponse,
    responses=ERROR_RESPONSES,
)
def repair_orders(
    dealer_id: DealerId,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    urgency: Annotated[int | None, Query(ge=1, le=3)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    session: Session = Depends(get_db),
) -> RepairOrdersResponse:
    return read_api.get_repair_orders(
        session,
        dealer_id=dealer_id,
        page=page,
        page_size=page_size,
        urgency=urgency,
        query=q,
    )


@router.get(
    "/inventory",
    response_model=InventoryResponse,
    responses=ERROR_RESPONSES,
)
def inventory(
    dealer_id: DealerId,
    part_id: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    session: Session = Depends(get_db),
) -> InventoryResponse:
    return read_api.get_inventory(session, dealer_id=dealer_id, part_id=part_id)


@router.get(
    "/parts/search",
    response_model=PartSearchResponse,
    responses=ERROR_RESPONSES,
)
def search_parts(
    oem: Annotated[str, Query(min_length=1, max_length=64)],
    ro: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    session: Session = Depends(get_db),
) -> PartSearchResponse:
    return read_api.search_parts(session, oem=oem, ro_id=ro)
