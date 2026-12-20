import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import DailyCheckin, Deal, Goal, Inventory, PayComponent


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEED_SCRIPT = PROJECT_ROOT / "scripts" / "seed_demo_data.py"


def test_seed_demo_data_inserts_expected_rows_and_is_idempotent(tmp_path):
    database_path = tmp_path / "demo.db"
    command = [
        sys.executable,
        str(SEED_SCRIPT),
        "--database-path",
        str(database_path),
    ]
    first_run = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=True,
        text=True,
    )

    assert "Inserted 1 monthly goal (DEMO-MONTHLY-GOAL)" in first_run.stdout
    assert "DEMO-DEAL-001: $245.00 commission" in first_run.stdout
    assert first_run.stderr == ""

    engine = create_engine(URL.create("sqlite", database=str(database_path)))
    try:
        with Session(engine) as session:
            assert session.query(Goal).count() == 1
            assert session.query(DailyCheckin).count() == 2
            assert session.query(Deal).count() == 2
            assert session.query(Inventory).count() == 3

            first_deal = session.query(Deal).filter_by(
                stock_number="DEMO-DEAL-001"
            ).one()
            components = session.query(PayComponent).filter_by(
                deal_id=first_deal.id
            )
            commission = sum(
                (
                    component.amount
                    for component in components
                    if component.component_name != "units"
                ),
                Decimal("0"),
            )
            assert commission == Decimal("245.00")
            assert first_deal.deal_date in {date.today(), date.today() - timedelta(days=1)}

        second_run = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            capture_output=True,
            check=True,
            text=True,
        )
        assert second_run.stdout.strip() == "already seeded"
        assert second_run.stderr == ""

        with Session(engine) as session:
            assert session.query(Goal).count() == 1
            assert session.query(DailyCheckin).count() == 2
            assert session.query(Deal).count() == 2
            assert session.query(Inventory).count() == 3
    finally:
        engine.dispose()
