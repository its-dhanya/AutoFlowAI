from sqlalchemy.orm import Session

from ..models import Dealer


def get_dealer(session: Session, dealer_id: str) -> Dealer | None:
    return session.get(Dealer, dealer_id)
