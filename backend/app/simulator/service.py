"""Generate live repair orders using the imported operational source data."""
from __future__ import annotations

import logging
import os
import random
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from ..db.connection import get_session_factory
from ..db.models import Dealer, Part, PartFitment, RepairOrder, RepairOrderPart, Vehicle


logger = logging.getLogger(__name__)
DEFAULT_INTERVAL_SECONDS = 30.0
MAX_INTERVAL_SECONDS = 86_400.0
_LIVE_ID_NAMESPACE = uuid.UUID("1115ce5a-b28b-4dd9-b3fc-b57c8d4013a4")
_JOB_PART_CATEGORIES = {
    "AC compressor": ("ACC",),
    "AC gas refill": ("ACG",),
    "Alternator replacement": ("ALT",),
    "Battery replacement": ("BAT",),
    "Brake disc replacement": ("BP", "BD"),
    "Clutch replacement": ("CLT",),
    "Front brake pads": ("BP",),
    "Front strut replacement": ("STR",),
    "Oil service": ("OIL",),
    "Timing belt replacement": ("TMB",),
    "Wiper replacement": ("WIP",),
    "Engine tune-up": ("AIR", "OIL", "SPK"),
}


def configured_interval_seconds() -> float:
    """Read and validate the continuous-generation interval from the environment."""
    raw_value = os.getenv(
        "LIVE_SIMULATOR_INTERVAL_SECONDS",
        str(DEFAULT_INTERVAL_SECONDS),
    )
    try:
        interval = float(raw_value)
    except ValueError as exc:
        raise RuntimeError(
            "LIVE_SIMULATOR_INTERVAL_SECONDS must be a positive number"
        ) from exc
    if not 0 < interval <= MAX_INTERVAL_SECONDS:
        raise RuntimeError(
            "LIVE_SIMULATOR_INTERVAL_SECONDS must be greater than 0 and no more "
            "than 86400"
        )
    return interval


@dataclass(frozen=True)
class GeneratedOrder:
    order: RepairOrder
    created: bool


def _order_id(idempotency_key: str | None) -> str:
    if idempotency_key is None:
        return f"LIVE-{uuid.uuid4().hex.upper()}"
    digest = uuid.uuid5(_LIVE_ID_NAMESPACE, idempotency_key).hex.upper()
    return f"LIVE-{digest}"


def _required_part_categories(job: str) -> tuple[str, ...]:
    return _JOB_PART_CATEGORIES.get(job, ())


def _generate_order(
    session: Session,
    ro_id: str,
    now: datetime,
    rng: random.Random,
) -> RepairOrder:
    dealers = session.scalars(
        select(Dealer).where(Dealer.type == "dealer").order_by(Dealer.dealer_id)
    ).all()
    if not dealers:
        raise RuntimeError("No dealerships are available for live order generation")

    vehicles_by_dealer: dict[str, list[Vehicle]] = {}
    vehicles = session.scalars(select(Vehicle).order_by(Vehicle.vehicle_id)).all()
    for vehicle in vehicles:
        vehicles_by_dealer.setdefault(vehicle.home_dealer_id, []).append(vehicle)
    eligible_dealers = [
        dealer for dealer in dealers if vehicles_by_dealer.get(dealer.dealer_id)
    ]
    if not eligible_dealers:
        raise RuntimeError("No dealer has an associated vehicle for live order generation")

    dealer = rng.choice(eligible_dealers)
    vehicle = rng.choice(vehicles_by_dealer[dealer.dealer_id])

    templates = session.scalars(
        select(RepairOrder)
        .where(RepairOrder.ro_id.not_like("LIVE-%"))
        .order_by(RepairOrder.ro_id)
    ).all()
    if not templates:
        raise RuntimeError("No repair-order service templates are available")
    template = rng.choice(templates)

    fitments = session.scalars(
        select(PartFitment)
        .where(
            PartFitment.make == vehicle.make,
            PartFitment.model == vehicle.model,
            PartFitment.year_from <= vehicle.year,
            PartFitment.year_to >= vehicle.year,
        )
        .order_by(PartFitment.part_id)
    ).all()
    fitment_part_ids = {fitment.part_id for fitment in fitments}
    fitment_parts = (
        session.scalars(
            select(Part)
            .where(Part.part_id.in_(fitment_part_ids))
            .order_by(Part.part_id)
        ).all()
        if fitment_part_ids
        else []
    )
    suitable_parts = [
        part
        for part in fitment_parts
        if part.unique_to_dealer is None or part.unique_to_dealer == dealer.dealer_id
    ]

    required_parts = []
    for category in _required_part_categories(template.job):
        matching_parts = [part for part in suitable_parts if part.category == category]
        if not matching_parts:
            continue
        part = rng.choice(matching_parts)
        quantity = 2 if category in ("BP", "BD", "STR") else 1
        required_parts.append(
            RepairOrderPart(ro_id=ro_id, part_id=part.part_id, qty=quantity)
        )

    duration_min = max(15, int(round(template.duration_min * rng.uniform(0.9, 1.1))))
    # the workshop runs 08:00-18:00 (minute 0-600): the car arrives early enough to be finished and promised by close
    latest_arrival = max(0, DAY_END_MIN - duration_min - 45)
    arrival_min = min(max(now.hour * 60 + now.minute - 8 * 60, 0) + rng.randint(0, 10), latest_arrival)
    promised_min = min(arrival_min + duration_min + rng.randint(45, 180), DAY_END_MIN)
    # live orders join the planned day (day 0), so they carry that day's date rather than the wall-clock date
    day_date = session.scalar(
        select(RepairOrder.date)
        .where(RepairOrder.dealer_id == dealer.dealer_id, RepairOrder.day_index == 0,
               RepairOrder.ro_id.not_like("LIVE-%"))
        .limit(1)
    )

    return RepairOrder(
        ro_id=ro_id,
        dealer_id=dealer.dealer_id,
        vehicle_id=vehicle.vehicle_id,
        job=template.job,
        skill=template.skill,
        duration_min=duration_min,
        bay_types=template.bay_types,
        urgency_1to3=template.urgency_1to3,
        reason=template.reason,
        day_index=0,
        date=day_date or now.date(),
        arrival_min=arrival_min,
        promised_min=promised_min,
        required_parts=required_parts,
    )


DAY_END_MIN = 600


def create_live_order(
    session: Session,
    *,
    idempotency_key: str | None = None,
    now: datetime | None = None,
    rng: random.Random | None = None,
) -> GeneratedOrder:
    """Insert a live repair order and its part lines in one transaction.

    A supplied idempotency key maps to the same primary key on every retry. A
    conflict after a commit succeeds is treated as a replay, not a second order.
    """
    if idempotency_key is not None and not 1 <= len(idempotency_key) <= 128:
        raise ValueError("Idempotency key must contain between 1 and 128 characters")

    ro_id = _order_id(idempotency_key)
    generated_at = now or datetime.now()
    random_source = rng or random.Random()

    try:
        with session.begin():
            existing = session.get(RepairOrder, ro_id)
            if existing is not None:
                logger.info("Live repair order replay: %s", ro_id)
                return GeneratedOrder(order=existing, created=False)

            order = _generate_order(session, ro_id, generated_at, random_source)
            session.add(order)
    except IntegrityError:
        session.rollback()
        existing = session.get(RepairOrder, ro_id)
        if existing is not None:
            logger.info("Live repair order replay after insert conflict: %s", ro_id)
            return GeneratedOrder(order=existing, created=False)
        logger.exception("Live repair order insertion failed: %s", ro_id)
        raise
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Live repair order insertion failed: %s", ro_id)
        raise
    except Exception:
        session.rollback()
        logger.exception("Live repair order generation failed: %s", ro_id)
        raise

    logger.info(
        "Generated live repair order %s dealer=%s vehicle=%s job=%r parts=%d",
        order.ro_id,
        order.dealer_id,
        order.vehicle_id,
        order.job,
        len(order.required_parts),
    )
    return GeneratedOrder(order=order, created=True)


class BackgroundSimulator:
    """Own a pausable worker thread; API handlers only signal its state."""

    def __init__(
        self,
        interval_seconds: float | None = None,
        session_factory_provider: Callable[[], sessionmaker[Session]] = get_session_factory,
    ) -> None:
        interval = (
            configured_interval_seconds()
            if interval_seconds is None
            else interval_seconds
        )
        self._validate_interval(interval)
        self._interval_seconds = interval
        self._session_factory_provider = session_factory_provider
        self._condition = threading.Condition()
        self._running = False
        self._shutdown = False
        self._thread: threading.Thread | None = None
        self._generated_count = 0
        self._failure_count = 0
        self._last_order_id: str | None = None

    @staticmethod
    def _validate_interval(interval_seconds: float) -> None:
        if not 0 < interval_seconds <= MAX_INTERVAL_SECONDS:
            raise ValueError(
                "interval_seconds must be greater than 0 and no more than 86400"
            )

    def start(self, interval_seconds: float | None = None) -> dict[str, object]:
        if interval_seconds is not None:
            self._validate_interval(interval_seconds)
        with self._condition:
            if self._shutdown:
                raise RuntimeError("Simulator has been shut down")
            if interval_seconds is not None:
                self._interval_seconds = interval_seconds
            if not self._running:
                self._running = True
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._run,
                    name="live-repair-order-simulator",
                    daemon=True,
                )
                self._thread.start()
            self._condition.notify_all()
            return self.status()

    def pause(self) -> dict[str, object]:
        with self._condition:
            self._running = False
            self._condition.notify_all()
            return self.status()

    def status(self) -> dict[str, object]:
        with self._condition:
            return {
                "running": self._running,
                "interval_seconds": self._interval_seconds,
                "generated_count": self._generated_count,
                "failure_count": self._failure_count,
                "last_order_id": self._last_order_id,
            }

    def shutdown(self) -> None:
        with self._condition:
            self._running = False
            self._shutdown = True
            self._condition.notify_all()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join()
        with self._condition:
            if self._thread is thread:
                self._thread = None
            self._shutdown = False

    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._running and not self._shutdown:
                    self._condition.wait()
                if self._shutdown:
                    return
                self._condition.wait(timeout=self._interval_seconds)
                if self._shutdown:
                    return
                if not self._running:
                    continue

            idempotency_key = uuid.uuid4().hex
            ro_id = _order_id(idempotency_key)
            session: Session | None = None
            try:
                session = self._session_factory_provider()()
                result = create_live_order(session, idempotency_key=idempotency_key)
                with self._condition:
                    if result.created:
                        self._generated_count += 1
                    self._last_order_id = result.order.ro_id
            except Exception:
                with self._condition:
                    self._failure_count += 1
                logger.exception("Background live repair order generation failed: %s", ro_id)
            finally:
                if session is not None:
                    session.close()
