from datetime import date
from decimal import Decimal
import pandas as pd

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


def test_sales_log_merges_imported_deal_history_by_sale_date(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "sales.db")))
    create_db(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE TABLE deal_history (
                id INTEGER PRIMARY KEY,
                deal_id TEXT NOT NULL,
                source_file TEXT NOT NULL,
                source TEXT NOT NULL,
                store TEXT NOT NULL,
                stock_no TEXT,
                vin TEXT,
                sale_date TEXT,
                model TEXT,
                sale_price NUMERIC,
                trade_allowance NUMERIC,
                front_gross NUMERIC,
                backend_gross NUMERIC,
                counts_toward_units INTEGER NOT NULL,
                date_candidates TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.exec_driver_sql(
            "INSERT INTO deal_history "
            "(deal_id,source_file,source,store,stock_no,sale_date,model,front_gross,backend_gross,counts_toward_units) "
            "VALUES ('H-1','packet.pdf','sanitized','imperial_chevrolet','S-900','2026-12-10','Tahoe',NULL,NULL,1)"
        )
        connection.exec_driver_sql(
            "INSERT INTO deal_history "
            "(deal_id,source_file,source,store,stock_no,sale_date,model,front_gross,backend_gross,counts_toward_units) "
            "VALUES ('H-2','ford.pdf','sanitized','other_store','F-900','2026-12-11','Transit',NULL,NULL,0)"
        )

    deals = load_sales_log(
        date(2026, 12, 1),
        date(2026, 12, 31),
        engine=engine,
    )

    assert len(deals) == 2
    assert set(deals["Source"]) == {"Imported packet"}
    assert "Other store (non-counting)" in set(deals["Store"])
    assert float(deals["Units"].sum()) == 1.0
    engine.dispose()


def test_summarize_sales_log_ignores_missing_deal_ids(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "sales.db")))
    seed_sales_log(engine)

    deals = load_sales_log(
        date(2026, 3, 1),
        date(2026, 3, 31),
        engine=engine,
    )
    mixed_rows = deals.to_dict("records")
    mixed_rows.append(
        {
            "Date": date(2026, 3, 31),
            "Stock Number": "IMPORTED",
            "Year": None,
            "Model": "Tahoe",
            "Deal Type": "Imported",
            "Source": "Imported packet",
            "Store": "Imperial Chevrolet",
            "Units": 1.0,
            "Front Gross": None,
            "Back Gross": None,
            "Total Gross": None,
            "Deal Pay": 0.0,
            "_deal_id": None,
        }
    )
    deals = pd.DataFrame(mixed_rows, columns=deals.columns)

    summary = summarize_sales_log(deals, engine=engine)
    assert summary["units"] == 11.0
    assert summary["total_pay"] is None
    engine.dispose()


def test_sales_log_keeps_missing_gross_unverified(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "incomplete.db")))
    create_db(engine)
    with Session(engine) as session, session.begin():
        session.add(
            Deal(
                deal_date=date(2026, 3, 5),
                stock_number="INCOMPLETE",
                front_gross=Decimal("500"),
            )
        )

    deals = load_sales_log(engine=engine)
    summary = summarize_sales_log(deals, engine=engine)

    assert pd.isna(deals.loc[0, "Back Gross"])
    assert pd.isna(deals.loc[0, "Deal Pay"])
    assert summary["back_gross"] is None
    assert summary["total_gross"] is None
    assert summary["total_pay"] is None
    engine.dispose()


def test_empty_date_range_summary_is_zero(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "empty-range.db")))
    create_db(engine)

    deals = load_sales_log(
        date(2026, 12, 1),
        date(2026, 12, 31),
        engine=engine,
    )
    assert deals.empty
    assert summarize_sales_log(deals, engine=engine)["units"] == 0.0
    engine.dispose()
