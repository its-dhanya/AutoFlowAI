from math import ceil

from sqlalchemy.orm import Session

from ..db.repositories import common, dashboard, inventory, parts, repair_orders
from ..db.repositories.parts import DEFAULT_HOME_DEALER_ID
from ..db.models import Dealer
from ..schemas.read import (
    DashboardResponse,
    HistoricalKpis,
    InventoryItemResponse,
    InventoryResponse,
    InventorySummary,
    PartOfferResponse,
    PartSearchResponse,
    Pagination,
    RepairOrderCounts,
    RepairOrderItem,
    RepairOrdersResponse,
    RejectedPartOfferResponse,
    RequiredPartResponse,
    ResourceSummary,
    VehicleResponse,
)
from .errors import ResourceNotFound


def _require_dealer(session: Session, dealer_id: str) -> Dealer:
    dealer = common.get_dealer(session, dealer_id)
    if dealer is None:
        raise ResourceNotFound(f"Unknown dealer: {dealer_id}")
    return dealer


def get_dashboard(session: Session, dealer_id: str) -> DashboardResponse:
    dealer = _require_dealer(session, dealer_id)
    counts = dashboard.get_dashboard_counts(session, dealer_id)
    # Utilization needs a schedule. The recovery planner keeps one for the dealer-day it is planning (the home
    # dealer); other dealers have none.
    from .. import orchestrator
    util = orchestrator.utilization(dealer_id)
    if util:
        notes = [
            f"Utilization for {util['date']} from the {util['basis']}: {util['scheduled']} of "
            f"{util['repair_orders']} repair orders scheduled.",
            f"Technician utilization = scheduled work ÷ shift hours of {util['techs']} technicians "
            "(announced absences removed).",
            f"Bay utilization = scheduled work ÷ 10 opening hours × {util['bays']} bays.",
        ]
    elif orchestrator.utilization_pending(dealer_id):
        notes = [
            f"Utilization for {dealer_id} is being calculated from today's schedule. Refresh in a few seconds.",
        ]
    else:
        notes = [
            "Technician utilization is unavailable: the recovery planner is not scheduling this dealer.",
            "Bay utilization is unavailable: the recovery planner is not scheduling this dealer.",
            "Technician availability is not inferred. The resource summary reports "
            "technicians with upcoming absence disruptions separately.",
        ]
    return DashboardResponse(
        dealer_id=dealer.dealer_id,
        dealer_name=dealer.name,
        repair_orders=RepairOrderCounts(**counts["repair_orders"]),
        inventory=InventorySummary(**counts["inventory"]),
        resources=ResourceSummary(**counts["resources"]),
        historical=HistoricalKpis(**counts["historical"]),
        technician_utilization_pct=util["technician_pct"] if util else None,
        bay_utilization_pct=util["bay_pct"] if util else None,
        kpi_notes=notes,
    )


def get_repair_orders(
    session: Session,
    dealer_id: str,
    page: int,
    page_size: int,
    urgency: int | None,
    query: str | None,
    day_index: int | None = None,
) -> RepairOrdersResponse:
    _require_dealer(session, dealer_id)
    records, total = repair_orders.list_repair_orders(
        session,
        dealer_id=dealer_id,
        page=page,
        page_size=page_size,
        urgency=urgency,
        query=query,
        day_index=day_index,
    )
    items = [
        RepairOrderItem(
            ro_id=record.ro_id,
            dealer_id=record.dealer_id,
            vehicle=VehicleResponse(
                vehicle_id=record.vehicle.vehicle_id,
                make=record.vehicle.make,
                model=record.vehicle.model,
                year=record.vehicle.year,
                mileage_km=record.vehicle.mileage_km,
            ),
            job=record.job,
            skill=record.skill,
            duration_min=record.duration_min,
            bay_types=record.bay_types.split("|"),
            urgency_1to3=record.urgency_1to3,
            reason=record.reason,
            day_index=record.day_index,
            date=record.date,
            arrival_min=record.arrival_min,
            promised_min=record.promised_min,
            required_parts=[
                RequiredPartResponse(
                    part_id=line.part_id,
                    name=line.part.name,
                    qty=line.qty,
                )
                for line in record.required_parts
            ],
        )
        for record in records
    ]
    return RepairOrdersResponse(
        items=items,
        pagination=Pagination(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=ceil(total / page_size) if total else 0,
        ),
    )


def get_inventory(
    session: Session,
    dealer_id: str,
    part_id: str | None,
) -> InventoryResponse:
    _require_dealer(session, dealer_id)
    if part_id is not None and parts.get_part(session, part_id) is None:
        raise ResourceNotFound(f"Unknown part: {part_id}")
    records = inventory.list_inventory(session, dealer_id, part_id)
    return InventoryResponse(
        items=[
            InventoryItemResponse(
                location_id=row.location_id,
                dealer_name=dealer.name,
                part_id=part.part_id,
                part_name=part.name,
                unit_price_inr=part.unit_price_inr,
                on_hand=row.on_hand,
                reserved=row.reserved,
                damaged=row.damaged,
                reorder_point=row.reorder_point,
                available=max(row.on_hand - row.reserved - row.damaged, 0),
            )
            for row, dealer, part in records
        ]
    )


def search_parts(
    session: Session,
    oem: str,
    ro_id: str | None,
) -> PartSearchResponse:
    required_part = parts.get_part(session, oem)
    if required_part is None:
        raise ResourceNotFound(f"Unknown part: {oem}")

    order_date = None
    vehicle = None
    destination_dealer_id = DEFAULT_HOME_DEALER_ID
    if ro_id is not None:
        context = parts.get_repair_order_context(session, ro_id)
        if context is None:
            raise ResourceNotFound(f"Unknown repair order: {ro_id}")
        order, vehicle = context
        destination_dealer_id = order.dealer_id
        order_date = order.date

    if common.get_dealer(session, destination_dealer_id) is None:
        raise ResourceNotFound(
            f"Unknown destination dealer: {destination_dealer_id}"
        )

    rows, interchange_approval = parts.find_part_offers(
        session,
        required_part_id=oem,
        destination_dealer_id=destination_dealer_id,
    )
    candidate_ids = {row.part_id for row, _, _, _ in rows}
    fitment_ids = (
        parts.matching_fitments(
            session,
            list(candidate_ids),
            vehicle.make,
            vehicle.model,
            vehicle.year,
        )
        if vehicle is not None and candidate_ids
        else candidate_ids
    )
    delays = parts.get_planned_part_delays(
        session,
        source_dealer_ids={row.location_id for row, _, _, _ in rows},
        part_ids=candidate_ids,
        order_date=order_date,
    )

    offers = []
    rejected = []
    for stock, dealer, candidate, route in rows:
        alternate = candidate.part_id != oem
        if alternate and not interchange_approval.get(candidate.part_id, False):
            rejected.append(
                RejectedPartOfferResponse(
                    dealer=stock.location_id,
                    part=candidate.part_id,
                    reason=f"Not an approved interchange for {oem}",
                )
            )
            continue
        if alternate and vehicle is None:
            rejected.append(
                RejectedPartOfferResponse(
                    dealer=stock.location_id,
                    part=candidate.part_id,
                    reason="Vehicle fitment cannot be verified without a repair order",
                )
            )
            continue
        if vehicle is not None and candidate.part_id not in fitment_ids:
            rejected.append(
                RejectedPartOfferResponse(
                    dealer=stock.location_id,
                    part=candidate.part_id,
                    reason=(
                        f"Fitment table: does not fit {vehicle.make} "
                        f"{vehicle.model} {vehicle.year}"
                    ),
                )
            )
            continue
        available = max(stock.on_hand - stock.reserved - stock.damaged, 0)
        if available <= 0:
            rejected.append(
                RejectedPartOfferResponse(
                    dealer=stock.location_id,
                    part=candidate.part_id,
                    reason=(
                        f"No available stock (on hand {stock.on_hand}, "
                        f"reserved {stock.reserved}, damaged {stock.damaged})"
                    ),
                )
            )
            continue
        if route is None:
            rejected.append(
                RejectedPartOfferResponse(
                    dealer=stock.location_id,
                    part=candidate.part_id,
                    reason=f"No transfer route to {destination_dealer_id}",
                )
            )
            continue

        delay = delays.get((stock.location_id, candidate.part_id), 0)
        offers.append(
            PartOfferResponse(
                dealer=stock.location_id,
                dealer_name=dealer.name,
                part=candidate.part_id,
                alt=alternate,
                avail=available,
                unit_price=candidate.unit_price_inr,
                fee=route.fee_inr,
                eta=route.eta_min + delay,
                delay=delay,
                rel=float(route.reliability),
                km=route.km,
            )
        )
    offers.sort(key=lambda offer: (offer.eta, offer.unit_price, offer.dealer, offer.part))
    return PartSearchResponse(offers=offers, rejected=rejected)
