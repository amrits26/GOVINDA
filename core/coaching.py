"""Private daily scorecards, trend analysis, and approval-gated coaching insights."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import CoachingInsight, DailyCheckin, create_db, get_engine


CHECKIN_METRICS = (
    "contacts",
    "appointments_set",
    "demos",
    "write_ups",
    "deals_closed",
)
INSIGHT_CATEGORIES = {"skill", "activity", "mindset"}
INSIGHT_SOURCES = {"daily_review", "weekly_review", "user_saved"}
METRIC_LABELS = {
    "contacts": "contacts",
    "appointments_set": "appointments set",
    "demos": "demos",
    "write_ups": "write-ups",
    "deals_closed": "deals closed",
}


def _validate_count(value: int, metric: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{metric} must be a nonnegative integer")
    return value


def _validate_text(value: str, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must not be empty")
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(f"{field} must be no more than {max_length} characters")
    return value


def log_daily_checkin(
    checkin_date: date,
    contacts: int,
    appointments_set: int,
    demos: int,
    write_ups: int,
    deals_closed: int,
    notes: Optional[str] = None,
    *,
    engine: Optional[Engine] = None,
) -> dict:
    """Create or update the private check-in for a calendar date."""
    counts = {
        "contacts": _validate_count(contacts, "contacts"),
        "appointments_set": _validate_count(appointments_set, "appointments_set"),
        "demos": _validate_count(demos, "demos"),
        "write_ups": _validate_count(write_ups, "write_ups"),
        "deals_closed": _validate_count(deals_closed, "deals_closed"),
    }
    if notes is not None:
        if not isinstance(notes, str) or len(notes) > 4000:
            raise ValueError("notes must be no more than 4000 characters")
        notes = notes.strip() or None

    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        checkin = (
            session.query(DailyCheckin)
            .filter_by(checkin_date=checkin_date)
            .one_or_none()
        )
        if checkin is None:
            checkin = DailyCheckin(checkin_date=checkin_date, **counts, notes=notes)
            session.add(checkin)
        else:
            for metric, count in counts.items():
                setattr(checkin, metric, count)
            checkin.notes = notes
        session.flush()
        return daily_checkin_to_dict(checkin)


def get_daily_checkin(
    checkin_date: date, *, engine: Optional[Engine] = None
) -> Optional[dict]:
    """Return one check-in for a date, if it exists."""
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        checkin = (
            session.query(DailyCheckin)
            .filter_by(checkin_date=checkin_date)
            .one_or_none()
        )
        return daily_checkin_to_dict(checkin) if checkin is not None else None


def daily_checkin_to_dict(checkin: DailyCheckin) -> dict:
    return {
        "id": checkin.id,
        "checkin_date": checkin.checkin_date.isoformat(),
        **{metric: getattr(checkin, metric) for metric in CHECKIN_METRICS},
        "notes": checkin.notes,
        "coach_feedback": checkin.coach_feedback,
        "created_at": checkin.created_at.isoformat() if checkin.created_at else None,
    }


def analyze_checkin_trends(
    days: int = 14,
    *,
    as_of_date: Optional[date] = None,
    engine: Optional[Engine] = None,
) -> dict:
    """Compare average check-in metrics over two adjacent periods in the lookback."""
    if isinstance(days, bool) or not isinstance(days, int) or days < 2:
        raise ValueError("days must be an integer of at least 2")
    as_of_date = as_of_date or date.today()
    current_period_days = days // 2
    previous_period_days = days - current_period_days
    current_start = as_of_date - timedelta(days=current_period_days - 1)
    previous_end = current_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=previous_period_days - 1)

    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        checkins = (
            session.query(DailyCheckin)
            .filter(
                DailyCheckin.checkin_date >= previous_start,
                DailyCheckin.checkin_date <= as_of_date,
            )
            .order_by(DailyCheckin.checkin_date)
            .all()
        )

    previous_checkins = [
        checkin for checkin in checkins if checkin.checkin_date <= previous_end
    ]
    current_checkins = [
        checkin for checkin in checkins if checkin.checkin_date >= current_start
    ]

    def averages(rows: list[DailyCheckin]) -> dict[str, Optional[Decimal]]:
        return {
            metric: (
                sum(
                    (Decimal(getattr(row, metric)) for row in rows),
                    Decimal("0"),
                )
                / Decimal(len(rows))
                if rows
                else None
            )
            for metric in CHECKIN_METRICS
        }

    previous_averages = averages(previous_checkins)
    current_averages = averages(current_checkins)
    metrics = {}
    for metric in CHECKIN_METRICS:
        previous = previous_averages[metric]
        current = current_averages[metric]
        if previous is None or current is None:
            direction = "insufficient_data"
            percentage_change = None
        elif current > previous:
            direction = "up"
            percentage_change = (
                (current - previous) / abs(previous) * Decimal("100")
                if previous != 0
                else None
            )
        elif current < previous:
            direction = "down"
            percentage_change = (
                (current - previous) / abs(previous) * Decimal("100")
                if previous != 0
                else None
            )
        else:
            direction = "flat"
            percentage_change = Decimal("0")
        metrics[metric] = {
            "this_week_avg": current,
            "last_week_avg": previous,
            "direction": direction,
            "percentage_change": percentage_change,
        }

    def numeric_averages(
        values: dict[str, Optional[Decimal]],
    ) -> dict[str, Optional[float]]:
        return {
            metric: float(value) if value is not None else None
            for metric, value in values.items()
        }

    return {
        "days": days,
        "this_week": {
            "start_date": current_start,
            "end_date": as_of_date,
            "checkin_count": len(current_checkins),
            "averages": numeric_averages(current_averages),
        },
        "last_week": {
            "start_date": previous_start,
            "end_date": previous_end,
            "checkin_count": len(previous_checkins),
            "averages": numeric_averages(previous_averages),
        },
        "metrics": {
            metric: {
                **result,
                "this_week_avg": (
                    float(result["this_week_avg"])
                    if result["this_week_avg"] is not None
                    else None
                ),
                "last_week_avg": (
                    float(result["last_week_avg"])
                    if result["last_week_avg"] is not None
                    else None
                ),
                "percentage_change": (
                    float(result["percentage_change"])
                    if result["percentage_change"] is not None
                    else None
                ),
            }
            for metric, result in metrics.items()
        },
    }


def generate_coaching_prompt(
    period: str,
    *,
    as_of_date: Optional[date] = None,
    engine: Optional[Engine] = None,
) -> str:
    """Build a data-grounded reflection prompt with one or two focused questions."""
    normalized_period = _validate_text(period, "period", 30).casefold()
    if normalized_period not in {"daily", "weekly"}:
        raise ValueError("period must be 'daily' or 'weekly'")

    trend_days = 2 if normalized_period == "daily" else 14
    trends = analyze_checkin_trends(
        trend_days, as_of_date=as_of_date, engine=engine
    )
    lines = []
    declining = []
    for metric, trend in trends["metrics"].items():
        current = trend["this_week_avg"]
        previous = trend["last_week_avg"]
        if current is None or previous is None:
            lines.append(f"- {METRIC_LABELS[metric]}: not enough check-in data to compare.")
            continue
        if trend["percentage_change"] is None:
            change_text = "percentage change unavailable because the prior average was zero"
        else:
            change_text = f"{trend['percentage_change']:+.1f}%"
        lines.append(
            f"- {METRIC_LABELS[metric]}: {trend['direction']} "
            f"({previous:.2f} to {current:.2f} average per check-in, {change_text})."
        )
        if trend["direction"] == "down":
            declining.append((metric, trend))

    questions = []
    for metric, trend in declining[:2]:
        percentage = trend["percentage_change"]
        change = (
            f"{abs(percentage):.0f}%"
            if percentage is not None
            else "from the previous period"
        )
        time_reference = "today" if normalized_period == "daily" else "this week"
        questions.append(
            f"Your {METRIC_LABELS[metric]} average is down {change}. "
            f"What felt different in your process {time_reference}?"
        )
    if not questions:
        questions.append(
            "Which part of your daily process felt most effective, and what helped it work?"
        )
        if all(
            trend["direction"] == "flat"
            for trend in trends["metrics"].values()
        ):
            questions.append(
                "Is there one activity you want to intentionally improve next week?"
            )

    return (
        f"Reflect on the user's private {normalized_period} scorecard. "
        "Use only the supplied check-in trends, avoid generic advice, and ask one "
        "focused question (at most two if multiple metrics are declining). "
        "Do not treat this scorecard as customer or CRM data.\n"
        "Recent versus previous period trends:\n"
        + "\n".join(lines)
        + "\nQuestions to consider:\n"
        + "\n".join(f"- {question}" for question in questions)
    )


def propose_coaching_insight(category: str, content: str) -> dict:
    """Return an insight proposal; it is not persisted until approved by the user."""
    content = _validate_text(content, "Insight content", 4000)
    if category not in INSIGHT_CATEGORIES:
        raise ValueError("category must be skill, activity, or mindset")
    return {
        "status": "confirmation_required",
        "category": category,
        "content": content,
        "message": "Coaching insight proposed but not saved; user approval is required.",
    }


def save_coaching_insight(
    category: str,
    content: str,
    *,
    source: str = "user_saved",
    insight_date: Optional[date] = None,
    engine: Optional[Engine] = None,
) -> dict:
    """Persist a coaching insight after explicit approval."""
    proposal = propose_coaching_insight(category, content)
    if source not in INSIGHT_SOURCES:
        raise ValueError("source must be daily_review, weekly_review, or user_saved")
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        insight = CoachingInsight(
            insight_date=insight_date or date.today(),
            category=proposal["category"],
            content=proposal["content"],
            source=source,
            approved=True,
        )
        session.add(insight)
        session.flush()
        return coaching_insight_to_dict(insight)


def coaching_insight_to_dict(insight: CoachingInsight) -> dict:
    return {
        "id": insight.id,
        "insight_date": insight.insight_date.isoformat(),
        "category": insight.category,
        "content": insight.content,
        "source": insight.source,
        "approved": insight.approved,
    }


def get_saved_coaching_insights(
    days: int = 7,
    *,
    as_of_date: Optional[date] = None,
    engine: Optional[Engine] = None,
) -> list[dict]:
    """Return approved coaching insights recorded within the lookback window."""
    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        raise ValueError("days must be a positive integer")
    as_of_date = as_of_date or date.today()
    start_date = as_of_date - timedelta(days=days - 1)
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        insights = (
            session.query(CoachingInsight)
            .filter(
                CoachingInsight.approved.is_(True),
                CoachingInsight.insight_date >= start_date,
                CoachingInsight.insight_date <= as_of_date,
            )
            .order_by(CoachingInsight.insight_date.desc(), CoachingInsight.id.desc())
            .all()
        )
        return [coaching_insight_to_dict(insight) for insight in insights]


def get_coaching_insights(
    days: int = 7,
    *,
    as_of_date: Optional[date] = None,
    engine: Optional[Engine] = None,
) -> dict:
    """Return a weekly trend summary and approved insights from the requested days."""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 90:
        raise ValueError("days must be an integer between 1 and 90")
    trends = analyze_checkin_trends(14, as_of_date=as_of_date, engine=engine)
    insights = get_saved_coaching_insights(
        days, as_of_date=as_of_date, engine=engine
    )
    return {
        "trends": trends,
        "coaching_prompt": generate_coaching_prompt(
            "weekly", as_of_date=as_of_date, engine=engine
        ),
        "saved_insights": insights,
    }
