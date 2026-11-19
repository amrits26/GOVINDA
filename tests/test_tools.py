import json
from datetime import date
from decimal import Decimal

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

import core.tools as tools
from core.db import CoachingInsight, Deal, Followup, PayComponent, create_db
from core.inventory import import_inventory_csv


def seed_database(engine):
    create_db(engine)
    with Session(engine) as session:
        with session.begin():
            first = Deal(
                deal_date=date(2026, 3, 3),
                stock_number="S-101",
                customer_id="Bluebird",
                year=2025,
                model="Equinox",
                front_gross=Decimal("500"),
                back_gross=Decimal("100"),
                total_gross=Decimal("900"),
            )
            second = Deal(
                deal_date=date(2026, 3, 18),
                stock_number="S-102",
                customer_id="Maple",
                year=2026,
                model="Trax",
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
                        amount=Decimal("1.0"),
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
            session.add_all(
                [
                    Followup(
                        customer_id="Bluebird",
                        deal_id=first.id,
                        due_date=date(2026, 3, 25),
                        reason="Check in",
                        completed=False,
                    ),
                ]
            )


def test_monthly_stats_sum_units_gross_and_pay(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "tools.db")))
    seed_database(engine)
    monkeypatch.setattr(tools, "get_engine", lambda: engine)

    result = tools.calculate_monthly_stats(3, 2026)

    assert result["units"] == 1.5
    assert result["front_gross"] == 1300.0
    assert result["back_gross"] == 300.0
    assert result["total_gross"] == 2100.0
    assert result["total_pay"] == 274.0
    assert result["next_tier_progress"] == "1.5/10 units; 8.5 to next tier"
    engine.dispose()


def test_active_followups_only_returns_incomplete_rows(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "tools.db")))
    seed_database(engine)
    monkeypatch.setattr(tools, "get_engine", lambda: engine)

    result = tools.get_active_followups()

    assert result == [
        {
            "customer_id": "Bluebird",
            "due_date": "2026-03-25",
            "reason": "Check in",
        }
    ]
    engine.dispose()


def test_recent_deals_are_newest_first_and_bounded(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "tools.db")))
    seed_database(engine)
    monkeypatch.setattr(tools, "get_engine", lambda: engine)

    result = tools.get_recent_deals(limit=1)

    assert result == [
        {
            "date": "2026-03-18",
            "model": "Trax",
            "front_gross": 800.0,
            "total_gross": 1200.0,
        }
    ]
    engine.dispose()


def test_coaching_tools_return_trends_and_only_propose_insights(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "coaching-tools.db")))
    create_db(engine)
    monkeypatch.setattr(tools, "get_engine", lambda: engine)

    result = tools.get_coaching_insights(days=7)
    proposal = tools.TOOL_FUNCTIONS["save_coaching_insight"](
        category="mindset",
        content="Reflect on one small win.",
    )

    assert result["trends"]["metrics"]["contacts"]["direction"] == "insufficient_data"
    assert "Recent versus previous period trends" in result["coaching_prompt"]
    assert result["saved_insights"] == []
    assert proposal["status"] == "confirmation_required"
    with Session(engine) as session:
        assert session.query(CoachingInsight).count() == 0
    engine.dispose()


def test_search_inventory_tool_returns_bounded_vehicle_fields(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "inventory.db")))
    create_db(engine)
    inventory_path = tmp_path / "vehicles.csv"
    inventory_path.write_text(
        "stock_number,year,make,model,trim,condition,price,days_on_lot\n"
        "C-101,2025,Chevrolet,Equinox,LT,new,30000,8\n",
        encoding="utf-8",
    )
    import_inventory_csv(str(inventory_path), engine=engine)
    monkeypatch.setattr(tools, "get_engine", lambda: engine)

    result = tools.search_inventory(model="Equinox", max_price=32000, condition="new")

    assert result == [
        {
            "stock_number": "C-101",
            "year": 2025,
            "model": "Equinox",
            "trim": "LT",
            "price": 30000.0,
            "days_on_lot": 8,
        }
    ]
    engine.dispose()


def test_log_new_deal_requires_confirmation_before_persisting(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "tools.db")))
    create_db(engine)
    monkeypatch.setattr(tools, "get_engine", lambda: engine)
    arguments = {
        "stock_number": "S-201",
        "year": 2026,
        "model": "Blazer",
        "sale_price": 45000,
        "cost": 42000,
        "trade_allowance": 10000,
        "trade_acv": 8000,
        "back_gross": 1500,
        "desk_commissionable_front": 800,
    }

    draft = json.loads(tools.log_new_deal(**arguments))
    with Session(engine) as session:
        assert session.query(Deal).count() == 0

    assert draft["status"] == "confirmation_required"
    assert draft["formula_front_estimate"] == 500.0
    assert draft["pay_basis"] == "desk_commissionable_front"

    result = tools.log_new_deal(**arguments, confirmed=True)
    with Session(engine) as session:
        saved = session.query(Deal).one()
        assert saved.front_gross == Decimal("800.00")
    assert result.startswith("Successfully logged deal S-201.")
    engine.dispose()
