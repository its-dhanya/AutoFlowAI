"""Transactional persistence for recovery approvals, reservations, and replans."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, text, tuple_

from ..connection import get_session_factory
from ..models import DealerInventory, RecoveryApproval, RecoveryReplan


class ReservationConflict(RuntimeError):
    """A concurrent or persisted approval already consumes the requested stock."""


def _lock_writes(session) -> None:
    # Serializes recovery transitions across app workers. Row locks below additionally
    # protect the inventory rows whose quantities are being checked.
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(91423014, 32429)"))


def _scope_clause(model, dealer_id: str, day_index: int):
    return (model.dealer_id == dealer_id, model.day_index == day_index)


def reservations_from_approval(approved: dict | None) -> list[dict[str, Any]]:
    totals: Counter[tuple[str, str]] = Counter()
    if approved:
        for result in approved.get("sourcing", []):
            for line in result.get("lines", []):
                totals[(line["dealer"], line["part"])] += int(line["qty"])
    return [
        {"dealer_id": dealer, "part_id": part, "qty": qty}
        for (dealer, part), qty in sorted(totals.items())
        if qty
    ]


def persist_approval(
    *,
    dealer_id: str,
    day_index: int,
    service_date: str | None,
    policy: str,
    trigger: str,
    payload: dict,
    reservations: list[dict],
    replan_id: int | None = None,
) -> int:
    """Replace the current approval atomically after checking available stock."""
    factory = get_session_factory()
    with factory.begin() as session:
        _lock_writes(session)
        current = session.execute(
            select(RecoveryApproval)
            .where(
                *_scope_clause(RecoveryApproval, dealer_id, day_index),
                RecoveryApproval.status.in_(("active", "pending_replan")),
            )
            .order_by(RecoveryApproval.approval_id.desc())
            .with_for_update()
        ).scalars().all()
        replacing = {row.approval_id for row in current}

        requested = Counter()
        for line in reservations:
            requested[(line["dealer_id"], line["part_id"])] += int(line["qty"])
        keys = set(requested)
        for row in current:
            if row.status == "active":
                keys.update(
                    (line["dealer_id"], line["part_id"])
                    for line in (row.reservations or [])
                )
        inventory_rows = session.execute(
            select(DealerInventory)
            .where(tuple_(DealerInventory.location_id, DealerInventory.part_id).in_(sorted(keys)))
            .order_by(DealerInventory.location_id, DealerInventory.part_id)
            .with_for_update()
        ).scalars().all() if keys else []
        inventory = {(row.location_id, row.part_id): row for row in inventory_rows}

        active_rows = session.execute(
            select(RecoveryApproval).where(
                RecoveryApproval.status.in_(("active", "pending_replan")),
                RecoveryApproval.approval_id.not_in(replacing) if replacing else True,
            )
        ).scalars().all()
        already_reserved: Counter[tuple[str, str]] = Counter()
        for row in active_rows:
            for line in row.reservations or []:
                already_reserved[(line["dealer_id"], line["part_id"])] += int(line["qty"])

        for key, qty in requested.items():
            stock = inventory.get(key)
            if stock is None:
                raise ReservationConflict(f"Inventory row {key[0]}/{key[1]} no longer exists")
            available = stock.on_hand - stock.reserved - stock.damaged - already_reserved[key]
            if qty > available:
                raise ReservationConflict(
                    f"Only {max(0, available)} unreserved units remain for {key[0]}/{key[1]}"
                )

        for row in current:
            row.status = "superseded"
        pending_replans = session.execute(
            select(RecoveryReplan).where(
                *_scope_clause(RecoveryReplan, dealer_id, day_index),
                RecoveryReplan.status == "pending",
            )
        ).scalars().all()
        selected_replan = None
        for row in pending_replans:
            if replan_id is not None and row.replan_id == replan_id:
                selected_replan = row
            else:
                row.status = "superseded"
                row.resolved_at = datetime.now(timezone.utc)

        approval = RecoveryApproval(
            dealer_id=dealer_id,
            day_index=day_index,
            service_date=service_date,
            policy=policy,
            trigger=trigger,
            status="active",
            payload=payload,
            reservations=reservations,
        )
        session.add(approval)
        session.flush()
        if replan_id is not None:
            if selected_replan is None:
                raise RuntimeError("The pending replan record was not found")
            selected_replan.status = "approved"
            selected_replan.resolved_approval_id = approval.approval_id
            selected_replan.resolved_at = datetime.now(timezone.utc)
        return approval.approval_id


def persist_pending_replan(
    *,
    dealer_id: str,
    day_index: int,
    service_date: str | None,
    kind: str,
    description: str,
    payload: dict,
    previous_state: dict,
) -> int:
    factory = get_session_factory()
    with factory.begin() as session:
        _lock_writes(session)
        current = session.execute(
            select(RecoveryApproval)
            .where(
                *_scope_clause(RecoveryApproval, dealer_id, day_index),
                RecoveryApproval.status == "active",
            )
            .order_by(RecoveryApproval.approval_id.desc())
            .with_for_update()
        ).scalars().first()
        if current is not None:
            current.status = "pending_replan"
        for old in session.execute(
            select(RecoveryReplan).where(
                *_scope_clause(RecoveryReplan, dealer_id, day_index),
                RecoveryReplan.status == "pending",
            )
        ).scalars():
            old.status = "superseded"
            old.resolved_at = datetime.now(timezone.utc)
        record = RecoveryReplan(
            approval_id=current.approval_id if current else None,
            dealer_id=dealer_id,
            day_index=day_index,
            service_date=service_date,
            kind=kind,
            description=description,
            status="pending",
            payload=payload,
            previous_state=previous_state,
        )
        session.add(record)
        session.flush()
        return record.replan_id


def dismiss_replan(*, dealer_id: str, day_index: int, replan_id: int | None) -> dict:
    factory = get_session_factory()
    with factory.begin() as session:
        _lock_writes(session)
        statement = select(RecoveryReplan).where(
            *_scope_clause(RecoveryReplan, dealer_id, day_index),
            RecoveryReplan.status == "pending",
        )
        if replan_id is not None:
            statement = statement.where(RecoveryReplan.replan_id == replan_id)
        record = session.execute(statement.order_by(RecoveryReplan.replan_id.desc()).with_for_update()).scalars().first()
        if record is None:
            raise RuntimeError("The pending replan record was not found")
        record.status = "dismissed"
        record.resolved_at = datetime.now(timezone.utc)
        if record.approval_id is not None:
            approval = session.get(RecoveryApproval, record.approval_id)
            if approval is not None and approval.status == "pending_replan":
                approval.status = "active"
        return record.previous_state


def release_active(*, dealer_id: str, day_index: int) -> None:
    factory = get_session_factory()
    with factory.begin() as session:
        _lock_writes(session)
        rows = session.execute(
            select(RecoveryApproval)
            .where(
                *_scope_clause(RecoveryApproval, dealer_id, day_index),
                RecoveryApproval.status.in_(("active", "pending_replan")),
            )
            .with_for_update()
        ).scalars().all()
        for row in rows:
            # Explicit user release frees the plan; replacement/reset uses "superseded".
            row.status = "released"
        for row in session.execute(
            select(RecoveryReplan).where(
                *_scope_clause(RecoveryReplan, dealer_id, day_index),
                RecoveryReplan.status == "pending",
            )
        ).scalars():
            row.status = "superseded"
            row.resolved_at = datetime.now(timezone.utc)


def supersede_scopes(scopes: list[tuple[str, int]]) -> None:
    if not scopes:
        return
    factory = get_session_factory()
    with factory.begin() as session:
        _lock_writes(session)
        for dealer_id, day_index in set(scopes):
            current = session.execute(
                select(RecoveryApproval).where(
                    *_scope_clause(RecoveryApproval, dealer_id, day_index),
                    RecoveryApproval.status.in_(("active", "pending_replan")),
                )
            ).scalars().all()
            for row in current:
                row.status = "superseded"
            replans = session.execute(
                select(RecoveryReplan).where(
                    *_scope_clause(RecoveryReplan, dealer_id, day_index),
                    RecoveryReplan.status == "pending",
                )
            ).scalars().all()
            for row in replans:
                row.status = "superseded"
                row.resolved_at = datetime.now(timezone.utc)


def read_view(*, dealer_id: str, day_index: int) -> dict:
    factory = get_session_factory()
    with factory() as session:
        claims = []
        claim_rows = session.execute(
            select(RecoveryApproval).where(
                RecoveryApproval.status.in_(("active", "pending_replan")),
                RecoveryApproval.day_index == day_index,
            )
        ).scalars().all()
        for row in claim_rows:
            # A pending replan releases its claim for its own replacement plan. Other dealers
            # on this day still consume shared stock; claims on other days are out of this view.
            if row.status == "active" or (row.dealer_id, row.day_index) != (dealer_id, day_index):
                claims.extend(row.reservations or [])

        current = session.execute(
            select(RecoveryApproval)
            .where(
                *_scope_clause(RecoveryApproval, dealer_id, day_index),
                RecoveryApproval.status.in_(("active", "pending_replan")),
            )
            .order_by(RecoveryApproval.approval_id.desc())
        ).scalars().first()
        snapshot = None
        pending_replan_id = None
        previous_state = None
        if current is not None:
            if current.status == "pending_replan":
                replan = session.execute(
                    select(RecoveryReplan)
                    .where(
                        RecoveryReplan.approval_id == current.approval_id,
                        RecoveryReplan.status == "pending",
                    )
                    .order_by(RecoveryReplan.replan_id.desc())
                ).scalars().first()
                if replan is not None:
                    snapshot = (replan.payload or {}).get("state")
                    pending_replan_id = replan.replan_id
                    previous_state = replan.previous_state
            else:
                snapshot = (current.payload or {}).get("state")
        else:
            replan = session.execute(
                select(RecoveryReplan)
                .where(
                    *_scope_clause(RecoveryReplan, dealer_id, day_index),
                    RecoveryReplan.status == "pending",
                )
                .order_by(RecoveryReplan.replan_id.desc())
            ).scalars().first()
            if replan is not None:
                snapshot = (replan.payload or {}).get("state")
                pending_replan_id = replan.replan_id
                previous_state = replan.previous_state

        history_rows = session.execute(
            select(RecoveryApproval)
            .where(*_scope_clause(RecoveryApproval, dealer_id, day_index))
            .order_by(RecoveryApproval.created_at, RecoveryApproval.approval_id)
        ).scalars().all()
        history = [
            {
                "n": index,
                "policy": row.policy,
                "kpis": (row.payload or {}).get("kpis", {}),
                "trigger": row.trigger,
                "status": row.status,
            }
            for index, row in enumerate(history_rows, start=1)
        ]
        return {
            "snapshot": snapshot,
            "claims": claims,
            "history": history,
            "pending_replan_id": pending_replan_id,
            "previous_state": previous_state,
        }


def recovery_history(*, dealer_id: str, day_index: int) -> list[dict]:
    return read_view(dealer_id=dealer_id, day_index=day_index)["history"]
