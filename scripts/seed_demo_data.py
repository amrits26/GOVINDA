"""Seed the local GOVINDA database with clearly synthetic demo records."""

import argparse
import sys
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from core.config import load_config
from core.db import (
    DailyCheckin,
    Deal,
    Goal,
    Inventory,
    PayComponent,
    create_db,
    get_engine,
)
from core.gross import calculate_gross
from core.pay import calculate_deal_pay


DEMO_GOAL_NOTES = "FAKE DEMO GOAL - illustrative target only."
DEMO_CHECKIN_NOTES = "FAKE DEMO CHECK-IN - no customer details."
DEMO_DEAL_STOCK_NUMBERS = ("DEMO-DEAL-001", "DEMO-DEAL-002")
DEMO_INVENTORY_STOCK_NUMBERS = (
    "DEMO-INV-001",
    "DEMO-INV-002",
    "DEMO-INV-003",
)


def _demo_data_exists(session: Session) -> bool:
    return any(
        (
            session.query(Goal.id)
            .filter(Goal.notes == DEMO_GOAL_NOTES)
            .first()
            is not None,
            session.query(DailyCheckin.id)
            .filter(DailyCheckin.notes == DEMO_CHECKIN_NOTES)
            .first()
            is not None,
            session.query(Deal.id)
            .filter(Deal.stock_number.in_(DEMO_DEAL_STOCK_NUMBERS))
            .first()
            is not None,
            session.query(Inventory.id)
            .filter(Inventory.stock_number.in_(DEMO_INVENTORY_STOCK_NUMBERS))
            .first()
            is not None,
        )
    )


def _make_demo_deal(
    deal_date: date,
    stock_number: str,
    sale_price: int,
    cost: int,
    back_gross: int,
    pay_plan: dict,
) -> tuple[Deal, dict]:
    pack = Decimal(str(pay_plan["pack_default"]))
    gross = calculate_gross(
        sale_price,
        cost,
        pack,
        0,
        0,
        back_gross,
        pay_plan["holdback_pct_of_invoice"],
    )
    pay = calculate_deal_pay(
        back_gross,
        pay_plan,
        estimated_front_gross=gross["estimated_front_gross"],
    )
    deal = Deal(
        deal_date=deal_date,
        stock_number=stock_number,
        customer_id=f"DEMO-CUSTOMER-{stock_number[-3:]}",
        year=2025,
        make="Chevrolet",
        model="Equinox",
        trim="DEMO",
        sale_price=Decimal(str(sale_price)),
        cost=Decimal(str(cost)),
        pack=pack,
        holdback=gross["holdback"],
        trade_allowance=Decimal("0"),
        trade_acv=Decimal("0"),
        front_gross=pay["front_used"],
        back_gross=Decimal(str(back_gross)),
        total_gross=gross["total_gross"],
        deal_type="New",
        notes="FAKE DEMO RECORD - not a real customer or vehicle sale.",
    )
    return deal, pay


def seed_database(database_path: Path) -> dict | None:
    engine = get_engine(str(database_path))
    try:
        create_db(engine)
        with Session(engine) as session, session.begin():
            if _demo_data_exists(session):
                return None

            pay_plan = load_config()["pay_plan"]
            today = date.today()
            yesterday = today - timedelta(days=1)
            month_start = today.replace(day=1)
            month_end = today.replace(
                day=monthrange(today.year, today.month)[1]
            )

            session.add(
                Goal(
                    horizon="monthly",
                    target_units=Decimal("15"),
                    target_gross=Decimal("50000"),
                    target_pay=Decimal("5000"),
                    start_date=month_start,
                    end_date=month_end,
                    notes=DEMO_GOAL_NOTES,
                )
            )
            session.add_all(
                [
                    DailyCheckin(
                        checkin_date=today,
                        contacts=12,
                        appointments_set=3,
                        demos=2,
                        write_ups=1,
                        deals_closed=1,
                        notes=DEMO_CHECKIN_NOTES,
                    ),
                    DailyCheckin(
                        checkin_date=yesterday,
                        contacts=9,
                        appointments_set=2,
                        demos=1,
                        write_ups=1,
                        deals_closed=0,
                        notes=DEMO_CHECKIN_NOTES,
                    ),
                ]
            )

            deal_inputs = (
                (today, "DEMO-DEAL-001", 50_000, 46_000, 1_500),
                (yesterday, "DEMO-DEAL-002", 32_000, 30_000, 800),
            )
            first_deal_pay = None
            for deal_date, stock_number, sale_price, cost, back_gross in deal_inputs:
                deal, pay = _make_demo_deal(
                    deal_date,
                    stock_number,
                    sale_price,
                    cost,
                    back_gross,
                    pay_plan,
                )
                session.add(deal)
                session.flush()
                for component_name, amount in pay["components"].items():
                    session.add(
                        PayComponent(
                            deal_id=deal.id,
                            component_name=component_name,
                            amount=amount,
                            pay_period=deal_date.strftime("%Y-%m"),
                        )
                    )
                session.add(
                    PayComponent(
                        deal_id=deal.id,
                        component_name="units",
                        amount=Decimal("1"),
                        pay_period=deal_date.strftime("%Y-%m"),
                    )
                )
                if stock_number == "DEMO-DEAL-001":
                    first_deal_pay = pay

            session.add_all(
                [
                    Inventory(
                        stock_number="DEMO-INV-001",
                        vin="DEMO-VIN-000001",
                        year=2025,
                        make="Chevrolet",
                        model="Equinox",
                        trim="DEMO LT",
                        condition="new",
                        price=Decimal("29995"),
                        mileage=10,
                        exterior_color="White",
                        days_on_lot=12,
                        source="csv",
                    ),
                    Inventory(
                        stock_number="DEMO-INV-002",
                        vin="DEMO-VIN-000002",
                        year=2023,
                        make="Chevrolet",
                        model="Trax",
                        trim="DEMO LS",
                        condition="used",
                        price=Decimal("21900"),
                        mileage=18000,
                        exterior_color="Blue",
                        days_on_lot=45,
                        source="csv",
                    ),
                    Inventory(
                        stock_number="DEMO-INV-003",
                        vin="DEMO-VIN-000003",
                        year=2024,
                        make="Chevrolet",
                        model="Malibu",
                        trim="DEMO LT",
                        condition="used",
                        price=Decimal("24500"),
                        mileage=12000,
                        exterior_color="Black",
                        days_on_lot=22,
                        source="csv",
                    ),
                ]
            )

        assert first_deal_pay is not None
        return {
            "today": today,
            "yesterday": yesterday,
            "commission": first_deal_pay["pay_total"],
            "components": first_deal_pay["components"],
            "back_gross": Decimal("1500"),
            "back_rate": Decimal(str(pay_plan["back_end_spiff_pct"])),
        }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-path",
        type=Path,
        default=PROJECT_ROOT / "data" / "govinda.db",
        help="SQLite database to seed (defaults to data/govinda.db)",
    )
    args = parser.parse_args()

    seeded = seed_database(args.database_path)
    if seeded is None:
        print("already seeded")
        return 0

    front_components = [
        (name, amount)
        for name, amount in seeded["components"].items()
        if name != "back_spiff" and amount
    ]
    front_detail = " + ".join(
        f"${amount:,.2f} {name}" for name, amount in front_components
    )
    back_spiff = seeded["components"]["back_spiff"]
    back_rate_percent = seeded["back_rate"] * Decimal("100")
    commission_detail = (
        f"${seeded['commission']:,.2f} commission "
        f"({front_detail} + ${seeded['back_gross']:,.2f} back gross x "
        f"{back_rate_percent:g}% = ${back_spiff:,.2f} back_spiff)"
    )
    print(
        "Inserted 1 monthly goal (DEMO-MONTHLY-GOAL), "
        f"2 daily check-ins ({seeded['today']}, {seeded['yesterday']}), "
        "2 sample deals "
        f"(DEMO-DEAL-001: {commission_detail}; DEMO-DEAL-002), "
        "and 3 inventory rows "
        "(DEMO-INV-001, DEMO-INV-002, DEMO-INV-003)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
