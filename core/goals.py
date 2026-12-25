"""Goal creation and target-versus-actual progress calculations."""

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import Goal, GoalProgressSnapshot, create_db, get_engine
from core.sales_log import load_sales_log, summarize_sales_log


GOAL_HORIZONS = ("daily", "weekly", "monthly", "yearly")
PROGRESS_METRICS = ("units", "gross", "pay")


def _validate_horizon(horizon: str) -> None:
    if horizon not in GOAL_HORIZONS:
        raise ValueError(f"horizon must be one of: {', '.join(GOAL_HORIZONS)}")


def _as_nonnegative_decimal(value: float, field_name: str) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{field_name} must be a finite nonnegative amount")
    return amount


def create_goal(
    horizon: str,
    target_units: float,
    target_gross: float,
    target_pay: float,
    start_date: date,
    end_date: date,
    *,
    notes: Optional[str] = None,
    engine: Optional[Engine] = None,
) -> int:
    """Create a goal and return its database ID."""
    _validate_horizon(horizon)
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date")

    goal = Goal(
        horizon=horizon,
        target_units=_as_nonnegative_decimal(target_units, "target_units"),
        target_gross=_as_nonnegative_decimal(target_gross, "target_gross"),
        target_pay=_as_nonnegative_decimal(target_pay, "target_pay"),
        start_date=start_date,
        end_date=end_date,
        notes=notes,
    )
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        session.add(goal)
        session.flush()
        return goal.id


def get_active_goal(
    horizon: str, *, engine: Optional[Engine] = None
) -> Optional[dict]:
    """Return the newest goal configured for a horizon, if one exists."""
    _validate_horizon(horizon)
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        goal = (
            session.query(Goal)
            .filter(Goal.horizon == horizon)
            .order_by(Goal.created_at.desc(), Goal.id.desc())
            .first()
        )
        if goal is None:
            return None
        return {
            "id": goal.id,
            "horizon": goal.horizon,
            "target_units": goal.target_units,
            "target_gross": goal.target_gross,
            "target_pay": goal.target_pay,
            "start_date": goal.start_date,
            "end_date": goal.end_date,
            "notes": goal.notes,
        }


def calculate_goal_progress(
    goal_id: int,
    as_of_date: date,
    *,
    engine: Optional[Engine] = None,
) -> dict:
    """Calculate cumulative goal progress through a date and save a daily snapshot."""
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        goal = session.get(Goal, goal_id)
        if goal is None:
            raise ValueError(f"Goal {goal_id} does not exist")
        goal_data = {
            "id": goal.id,
            "target": {
                "units": goal.target_units,
                "gross": goal.target_gross,
                "pay": goal.target_pay,
            },
            "start_date": goal.start_date,
            "end_date": goal.end_date,
        }

    end_date = min(as_of_date, goal_data["end_date"])
    deals = load_sales_log(
        start_date=goal_data["start_date"],
        end_date=end_date,
        engine=engine,
    )
    summary = summarize_sales_log(deals, engine=engine)
    actual = {
        "units": Decimal(str(summary["units"])),
        "gross": (
            Decimal(str(summary["total_gross"]))
            if summary["total_gross"] is not None
            else None
        ),
        "pay": (
            Decimal(str(summary["total_pay"]))
            if summary["total_pay"] is not None
            else None
        ),
    }

    period_days = (goal_data["end_date"] - goal_data["start_date"]).days + 1
    if as_of_date < goal_data["start_date"]:
        elapsed_fraction = Decimal("0")
    elif as_of_date >= goal_data["end_date"]:
        elapsed_fraction = Decimal("1")
    else:
        elapsed_days = (as_of_date - goal_data["start_date"]).days + 1
        elapsed_fraction = Decimal(elapsed_days) / Decimal(period_days)

    days_remaining = (
        period_days
        if as_of_date < goal_data["start_date"]
        else max(0, (goal_data["end_date"] - as_of_date).days)
    )
    pace_percent = {}
    required_daily_pace = {}
    on_track_by_metric = {}
    for metric in PROGRESS_METRICS:
        target = goal_data["target"][metric]
        current = actual[metric]
        pace_percent[metric] = (
            current / target * Decimal("100")
            if target and current is not None
            else None
        )
        remaining = (
            max(Decimal("0"), target - current)
            if current is not None
            else None
        )
        required_daily_pace[metric] = (
            remaining / days_remaining
            if remaining is not None and days_remaining
            else (
                Decimal("0")
                if remaining == 0
                else None
            )
        )
        on_track_by_metric[metric] = (
            current >= target * elapsed_fraction
            if target and current is not None
            else (None if target else True)
        )

    active_metrics = [
        metric for metric in PROGRESS_METRICS if goal_data["target"][metric] > 0
    ]
    on_track = (
        None
        if any(actual[metric] is None for metric in active_metrics)
        else (
            bool(active_metrics)
            and all(on_track_by_metric[metric] for metric in active_metrics)
        )
    )

    if actual["gross"] is not None and actual["pay"] is not None:
        with Session(engine) as session, session.begin():
            snapshot = (
                session.query(GoalProgressSnapshot)
                .filter_by(goal_id=goal_id, snapshot_date=as_of_date)
                .one_or_none()
            )
            if snapshot is None:
                snapshot = GoalProgressSnapshot(
                    goal_id=goal_id,
                    snapshot_date=as_of_date,
                    actual_units=actual["units"],
                    actual_gross=actual["gross"],
                    actual_pay=actual["pay"],
                )
                session.add(snapshot)
            else:
                snapshot.actual_units = actual["units"]
                snapshot.actual_gross = actual["gross"]
                snapshot.actual_pay = actual["pay"]

    return {
        "target": goal_data["target"],
        "actual": actual,
        "pace_percent": pace_percent,
        "days_remaining": days_remaining,
        "required_daily_pace": required_daily_pace,
        "on_track": on_track,
        "on_track_by_metric": on_track_by_metric,
        "elapsed_percent": elapsed_fraction * Decimal("100"),
    }
