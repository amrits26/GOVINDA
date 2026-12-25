"""Storage and validation for pending deals."""

from datetime import date
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import PendingDeal, create_db, get_engine


VALID_STAGES = {"pending", "ordered", "financing", "delivered", "canceled"}


def add_pending_deal(
    *,
    stock_no: Optional[str] = None,
    vin: Optional[str] = None,
    model: Optional[str] = None,
    stage: str = "pending",
    expected_date: Optional[date] = None,
    note: Optional[str] = None,
    engine: Optional[Engine] = None,
) -> int:
    if stage not in VALID_STAGES:
        raise ValueError("Invalid pending deal stage")
    stock_no = stock_no.strip() or None if stock_no is not None else None
    vin = vin.strip() or None if vin is not None else None
    model = model.strip() or None if model is not None else None
    note = note.strip() or None if note is not None else None
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        row = PendingDeal(
            stock_no=stock_no,
            vin=vin,
            model=model,
            stage=stage,
            expected_date=expected_date.isoformat() if expected_date else None,
            archived=0,
        )
        session.add(row)
        session.flush()
        return row.id


def list_pending_deals(*, engine: Optional[Engine] = None) -> list[dict]:
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        rows = (
            session.query(PendingDeal)
            .filter(PendingDeal.archived == 0)
            .order_by(PendingDeal.created_at.desc(), PendingDeal.id.desc())
            .all()
        )
        return [
            {
                "id": row.id,
                "stock_no": row.stock_no,
                "vin": row.vin,
                "model": row.model,
                "stage": row.stage,
                "expected_date": row.expected_date,
                "note": row.note,
            }
            for row in rows
        ]


def archive_pending_deal(deal_id: int, *, engine: Optional[Engine] = None) -> None:
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        row = session.get(PendingDeal, deal_id)
        if row is not None:
            row.archived = 1


def update_pending_deal(
    deal_id: int,
    *,
    stock_no: Optional[str] = None,
    vin: Optional[str] = None,
    model: Optional[str] = None,
    stage: str,
    expected_date: Optional[date] = None,
    note: Optional[str] = None,
    engine: Optional[Engine] = None,
) -> None:
    if stage not in VALID_STAGES:
        raise ValueError("Invalid pending deal stage")
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        row = session.get(PendingDeal, deal_id)
        if row is None:
            raise ValueError("Pending deal does not exist")
        row.stock_no = stock_no.strip() or None if stock_no is not None else None
        row.vin = vin.strip() or None if vin is not None else None
        row.model = model.strip() or None if model is not None else None
        row.stage = stage
        row.expected_date = expected_date.isoformat() if expected_date else None
        row.note = note.strip() or None if note is not None else None
