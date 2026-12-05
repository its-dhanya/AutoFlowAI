from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Dealer, DealerInventory, Part


def list_inventory(
    session: Session,
    dealer_id: str,
    part_id: str | None,
) -> list[tuple[DealerInventory, Dealer, Part]]:
    statement = (
        select(DealerInventory, Dealer, Part)
        .join(Dealer, Dealer.dealer_id == DealerInventory.location_id)
        .join(Part, Part.part_id == DealerInventory.part_id)
        .where(DealerInventory.location_id == dealer_id)
    )
    if part_id is not None:
        statement = statement.where(DealerInventory.part_id == part_id)
    return list(
        session.execute(
            statement.order_by(DealerInventory.part_id)
        ).all()
    )
