from datetime import date
from decimal import Decimal

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import Deal, create_db
from core.reconciliation import get_missing_deals, reconcile_week


WEEK_START = date(2026, 3, 2)
WEEK_END = date(2026, 3, 8)


def seed_week_deals(engine):
    create_db(engine)
    with Session(engine) as session, session.begin():
        session.add_all(
            [
                Deal(
                    deal_date=date(2026, 3, 2),
                    stock_number="STOCK-1",
                    model="Equinox",
                    front_gross=Decimal("1000"),
                    back_gross=Decimal("1000"),
                ),
                Deal(
                    deal_date=date(2026, 3, 4),
                    stock_number="STOCK-2",
                    model="Trax",
                    front_gross=Decimal("1000"),
                    back_gross=Decimal("1000"),
                ),
                Deal(
                    deal_date=date(2026, 3, 8),
                    stock_number="STOCK-3",
                    model="Blazer",
                    front_gross=Decimal("1000"),
                    back_gross=Decimal("1000"),
                ),
            ]
        )


def test_reconcile_week_sums_deal_pay_and_reports_variance(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "reconcile.db")))
    seed_week_deals(engine)

    result = reconcile_week(WEEK_START, WEEK_END, 800, engine=engine)

    assert result["calculated"] == Decimal("690.00")
    assert result["actual"] == Decimal("800")
    assert result["variance"] == Decimal("110.00")
    assert result["deal_count"] == 3
    assert [deal["stock_number"] for deal in result["deals"]] == [
        "STOCK-1",
        "STOCK-2",
        "STOCK-3",
    ]
    assert all(deal["audit_trail"] for deal in result["deals"])
    engine.dispose()


def test_get_missing_deals_reports_both_sides(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "missing.db")))
    seed_week_deals(engine)

    differences = get_missing_deals(
        WEEK_START,
        WEEK_END,
        ["STOCK-1", "STOCK-2", "OFFICE-ONLY"],
        engine=engine,
    )

    assert [
        (item["missing_from"], item["stock_number"])
        for item in differences
    ] == [
        ("office", "STOCK-3"),
        ("govinda", "OFFICE-ONLY"),
    ]
    engine.dispose()
