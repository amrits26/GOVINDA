from datetime import date
from decimal import Decimal

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import Deal, PayComponent, create_db
from core.sales_log import load_sales_log, summarize_sales_log


def seed_sales_log(engine):
    create_db(engine)
    with Session(engine) as session, session.begin():
        first = Deal(
            deal_date=date(2026, 3, 3),
            stock_number="S-101",
            year=2025,
            model="Equinox",
            deal_type="New",
            front_gross=Decimal("500"),
            back_gross=Decimal("100"),
            total_gross=Decimal("900"),
        )
        second = Deal(
            deal_date=date(2026, 3, 18),
            stock_number="S-102",
            year=2026,
            model="Trax",
            deal_type="Used",
            front_gross=Decimal("800"),
            back_gross=Decimal("200"),
            total_gross=Decimal("1200"),
        )
        session.add_all([first, second])
        session.flush()
        session.add_all(
            [
                PayComponent(
                    deal_id=first.id,
                    component_name="units",
                    amount=Decimal("9.5"),
                    pay_period="2026-03",
                ),
                PayComponent(
                    deal_id=first.id,
                    component_name="flat_per_unit",
                    amount=Decimal("200"),
                    pay_period="2026-03",
                ),
                PayComponent(
                    deal_id=first.id,
                    component_name="back_spiff",
                    amount=Decimal("3"),
                    pay_period="2026-03",
                ),
                PayComponent(
                    deal_id=first.id,
                    component_name="onstar_activation_bonus",
                    amount=Decimal("25"),
                    pay_period="2026-03",
                ),
                PayComponent(
                    deal_id=second.id,
                    component_name="units",
                    amount=Decimal("0.5"),
                    pay_period="2026-03",
                ),
                PayComponent(
                    deal_id=second.id,
                    component_name="front_commission",
                    amount=Decimal("40"),
                    pay_period="2026-03",
                ),
                PayComponent(
                    deal_id=second.id,
                    component_name="back_spiff",
                    amount=Decimal("6"),
                    pay_period="2026-03",
                ),
            ]
        )


def test_sales_log_filters_and_summarizes_recorded_pay_with_volume_bonus(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "sales.db")))
    seed_sales_log(engine)

    deals = load_sales_log(
        date(2026, 3, 1),
        date(2026, 3, 31),
        deal_type="New",
        model="Equinox",
        engine=engine,
    )
    summary = summarize_sales_log(
        load_sales_log(date(2026, 3, 1), date(2026, 3, 31), engine=engine),
        engine=engine,
    )

    assert deals[["Stock Number", "Units", "Deal Pay"]].to_dict("records") == [
        {"Stock Number": "S-101", "Units": 9.5, "Deal Pay": 228.0}
    ]
    assert summary == {
        "units": 10.0,
        "front_gross": 1300.0,
        "back_gross": 300.0,
        "total_gross": 2100.0,
        "total_pay": 774.0,
    }
    engine.dispose()


def test_empty_sales_log_has_zero_summary(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "empty.db")))
    create_db(engine)

    deals = load_sales_log(engine=engine)

    assert deals.empty
    assert summarize_sales_log(deals, engine=engine) == {
        "units": 0.0,
        "front_gross": 0.0,
        "back_gross": 0.0,
        "total_gross": 0.0,
        "total_pay": 0.0,
    }
    engine.dispose()
