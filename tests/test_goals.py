from datetime import date
from decimal import Decimal

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import Deal, GoalProgressSnapshot, PayComponent, create_db
from core.goals import calculate_goal_progress, create_goal, get_active_goal


def test_monthly_goal_progress_and_on_track_status(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "goals.db")))
    create_db(engine)
    goal_id = create_goal(
        "monthly",
        target_units=15,
        target_gross=3000,
        target_pay=1500,
        start_date=date(2026, 3, 1),
        end_date=date(2026, 3, 31),
        engine=engine,
    )

    with Session(engine) as session, session.begin():
        for day in (2, 5, 9, 14, 19):
            deal = Deal(
                deal_date=date(2026, 3, day),
                stock_number=f"GOAL-{day}",
                front_gross=Decimal("500"),
                back_gross=Decimal("100"),
                total_gross=Decimal("500"),
            )
            session.add(deal)
            session.flush()
            session.add_all(
                [
                    PayComponent(
                        deal_id=deal.id,
                        component_name="units",
                        amount=Decimal("1"),
                        pay_period="2026-03",
                    ),
                    PayComponent(
                        deal_id=deal.id,
                        component_name="flat_per_unit",
                        amount=Decimal("100"),
                        pay_period="2026-03",
                    ),
                ]
            )

    progress = calculate_goal_progress(goal_id, date(2026, 3, 20), engine=engine)
    active_goal = get_active_goal("monthly", engine=engine)

    assert active_goal is not None
    assert active_goal["id"] == goal_id
    assert progress["actual"]["units"] == Decimal("5.0")
    assert progress["pace_percent"]["units"] == Decimal("5") / Decimal("15") * 100
    assert progress["days_remaining"] == 11
    assert progress["on_track"] is False

    with Session(engine) as session:
        snapshots = (
            session.query(GoalProgressSnapshot)
            .filter_by(goal_id=goal_id, snapshot_date=date(2026, 3, 20))
            .all()
        )
    assert len(snapshots) == 1
    engine.dispose()


def test_goal_progress_counts_half_deals(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "half-goal.db")))
    create_db(engine)
    goal_id = create_goal(
        "daily",
        target_units=1,
        target_gross=0,
        target_pay=0,
        start_date=date(2026, 3, 5),
        end_date=date(2026, 3, 5),
        engine=engine,
    )
    with Session(engine) as session, session.begin():
        deal = Deal(
            deal_date=date(2026, 3, 5),
            stock_number="HALF-1",
            total_gross=Decimal("100"),
        )
        session.add(deal)
        session.flush()
        session.add(
            PayComponent(
                deal_id=deal.id,
                component_name="units",
                amount=Decimal("0.5"),
                pay_period="2026-03",
            )
        )

    progress = calculate_goal_progress(goal_id, date(2026, 3, 5), engine=engine)

    assert progress["actual"]["units"] == Decimal("0.5")
    assert progress["pace_percent"]["units"] == Decimal("50.0")
    engine.dispose()


def test_goal_progress_marks_incomplete_gross_unverified_without_snapshot(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "incomplete.db")))
    create_db(engine)
    goal_id = create_goal(
        "daily",
        target_units=1,
        target_gross=500,
        target_pay=100,
        start_date=date(2026, 3, 5),
        end_date=date(2026, 3, 5),
        engine=engine,
    )
    with Session(engine) as session, session.begin():
        deal = Deal(
            deal_date=date(2026, 3, 5),
            stock_number="INCOMPLETE",
            front_gross=Decimal("500"),
        )
        session.add(deal)
        session.flush()
        session.add(
            PayComponent(
                deal_id=deal.id,
                component_name="units",
                amount=Decimal("1"),
                pay_period="2026-03",
            )
        )

    progress = calculate_goal_progress(goal_id, date(2026, 3, 5), engine=engine)

    assert progress["actual"]["units"] == Decimal("1.0")
    assert progress["actual"]["gross"] is None
    assert progress["actual"]["pay"] is None
    assert progress["on_track"] is None
    with Session(engine) as session:
        assert (
            session.query(GoalProgressSnapshot).filter_by(goal_id=goal_id).count()
            == 0
        )
    engine.dispose()
