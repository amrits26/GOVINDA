"""Exercise the dealership workflow against an isolated in-memory database."""

import csv
import sys
import traceback
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

for output_stream in (sys.stdout, sys.stderr):
    reconfigure = getattr(output_stream, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="backslashreplace")

from core.coaching import analyze_checkin_trends, get_daily_checkin, log_daily_checkin
from core.db import Deal, PayComponent, create_db
from core.deal_storage import save_reviewed_deal
from core.goals import calculate_goal_progress, create_goal
from core.inventory import import_inventory_csv, search_inventory
from core.reconciliation import reconcile_week


def audit() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        create_db(engine)
        today = date.today()
        month_start = today.replace(day=1)
        month_end = today.replace(day=monthrange(today.year, today.month)[1])

        goal_id = create_goal(
            "monthly",
            target_units=15,
            target_gross=50_000,
            target_pay=5_000,
            start_date=month_start,
            end_date=month_end,
            engine=engine,
        )
        print("✓ Step 1: Monthly goal created")

        log_daily_checkin(
            today,
            contacts=10,
            appointments_set=2,
            demos=1,
            write_ups=1,
            deals_closed=0,
            notes="E2E workflow check-in",
            engine=engine,
        )
        checkin = get_daily_checkin(today, engine=engine)
        assert checkin is not None and checkin["contacts"] == 10
        assert checkin["appointments_set"] == 2
        print("✓ Step 2: Daily check-in recorded")

        deal_id = save_reviewed_deal(
            engine,
            deal_date=today,
            stock_number="E2E-DEAL-001",
            year=today.year,
            model="Equinox",
            deal_type="New",
            sale_price=50_000,
            cost=46_000,
            trade_allowance=0,
            trade_acv=0,
            back_gross=1_500,
        )
        with Session(engine) as session:
            deal = session.get(Deal, deal_id)
            components = (
                session.query(PayComponent)
                .filter_by(deal_id=deal_id)
                .all()
            )
        assert deal is not None
        deal_pay = sum(
            (
                component.amount or Decimal("0")
                for component in components
                if component.component_name != "units"
            ),
            Decimal("0"),
        )
        assert deal_pay == Decimal("245.00"), (
            f"Expected deterministic deal pay $245.00, received ${deal_pay}"
        )
        print("✓ Step 3: Deal saved; deterministic commission is $245.00")

        week_start = today - timedelta(days=today.weekday())
        week_end = week_start + timedelta(days=6)
        reconciliation = reconcile_week(
            week_start,
            week_end,
            float(deal_pay),
            engine=engine,
        )
        assert reconciliation["calculated"] == deal_pay
        assert reconciliation["variance"] == Decimal("0.00")
        print("✓ Step 4: Weekly reconciliation variance is $0.00")

        progress = calculate_goal_progress(goal_id, today, engine=engine)
        assert progress["actual"]["units"] == Decimal("1.0")
        assert progress["actual"]["gross"] > 0
        print("✓ Step 5: Monthly goal progress advanced")

        trends = analyze_checkin_trends(14, as_of_date=today, engine=engine)
        assert trends["this_week"]["checkin_count"] == 1
        assert trends["this_week"]["averages"]["contacts"] == 10.0
        print("✓ Step 6: Coaching trends include today's check-in")

        with TemporaryDirectory() as temporary_directory:
            csv_path = Path(temporary_directory) / "mock_inventory.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.DictWriter(
                    csv_file,
                    fieldnames=[
                        "stock_number",
                        "year",
                        "make",
                        "model",
                        "trim",
                        "condition",
                        "price",
                        "mileage",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "stock_number": "E2E-INV-001",
                        "year": today.year,
                        "make": "Chevrolet",
                        "model": "Equinox",
                        "trim": "LT",
                        "condition": "new",
                        "price": "29995",
                        "mileage": "10",
                    }
                )
            import_result = import_inventory_csv(str(csv_path), engine=engine)
            matches = search_inventory(
                model="Equinox",
                max_price=30_000,
                engine=engine,
            )
        assert import_result["imported"] == 1, import_result
        assert any(vehicle["stock_number"] == "E2E-INV-001" for vehicle in matches)
        print("✓ Step 7: Imported vehicle is searchable")

        print("✅ E2E AUDIT PASSED")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        audit()
    except Exception as error:
        print(f"❌ E2E AUDIT FAILED: {type(error).__name__}: {error}", file=sys.stderr)
        traceback.print_exc()
        raise SystemExit(1) from error
