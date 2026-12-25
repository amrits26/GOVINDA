"""Deterministic work schedule and override helpers."""

import calendar
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import ScheduleOverride, WorkSchedule, create_db, get_engine


SUNDAY_ANCHOR = date(2026, 12, 27)


def month_calendar_weeks(year: int, month: int) -> list[list[date]]:
    """Return Monday-first weeks, preserving the seven weekday columns."""
    return calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)


def seed_schedule(engine: Optional[Engine] = None) -> None:
    engine = engine or get_engine()
    create_db(engine)
    defaults = [
        (0, "13:00", "21:00", 0, "none"),
        (1, "09:00", "17:00", 0, "none"),
        (2, "09:00", "17:00", 0, "none"),
        (3, "13:00", "21:00", 0, "none"),
        (4, None, None, 1, "none"),
        (5, "09:00", "18:00", 0, "none"),
        (6, "12:00", "18:00", 0, "sunday_alternating"),
    ]
    overrides = [
        ("2026-12-25", "09:00", "17:00", 0, "user reported working 12/25/26"),
        ("2026-12-27", "12:00", "18:00", 0, "anchor for alternating Sundays"),
    ]
    with Session(engine) as session, session.begin():
        for weekday, start_time, end_time, is_off, alternate_rule in defaults:
            row = session.get(WorkSchedule, weekday)
            if row is None:
                session.add(
                    WorkSchedule(
                        weekday=weekday,
                        start_time=start_time,
                        end_time=end_time,
                        is_off=is_off,
                        alternate_rule=alternate_rule,
                    )
                )
        for override_date, start_time, end_time, is_off, reason in overrides:
            row = session.get(ScheduleOverride, override_date)
            if row is None:
                session.add(
                    ScheduleOverride(
                        date=override_date,
                        start_time=start_time,
                        end_time=end_time,
                        is_off=is_off,
                        reason=reason,
                    )
                )


def add_schedule_override(
    override_date: date,
    *,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    is_off: bool = False,
    reason: Optional[str] = None,
    engine: Optional[Engine] = None,
) -> None:
    engine = engine or get_engine()
    create_db(engine)
    reason = reason.strip() or None if reason is not None else None
    with Session(engine) as session, session.begin():
        row = session.get(ScheduleOverride, override_date.isoformat())
        if row is None:
            row = ScheduleOverride(date=override_date.isoformat())
            session.add(row)
        row.start_time = start_time
        row.end_time = end_time
        row.is_off = 1 if is_off else 0
        row.reason = reason


def get_schedule_for_date(day: date, *, engine: Optional[Engine] = None) -> dict:
    engine = engine or get_engine()
    create_db(engine)
    seed_schedule(engine)
    with Session(engine) as session:
        override = session.get(ScheduleOverride, day.isoformat())
        if override is not None:
            return {
                "status": "off" if override.is_off else "working",
                "start_time": override.start_time,
                "end_time": override.end_time,
                "reason": override.reason,
                "source": "override",
            }
        rule = session.get(WorkSchedule, day.weekday())
        if rule is None:
            return {"status": "off", "start_time": None, "end_time": None, "reason": None, "source": "default"}

        if rule.alternate_rule == "sunday_alternating":
            delta = (day - SUNDAY_ANCHOR).days
            working = delta % 14 == 0
            if working:
                return {"status": "working", "start_time": rule.start_time, "end_time": rule.end_time, "reason": None, "source": "alternating"}
            return {"status": "off", "start_time": None, "end_time": None, "reason": None, "source": "alternating"}

        if rule.is_off:
            return {"status": "off", "start_time": None, "end_time": None, "reason": None, "source": "weekly"}
        return {"status": "working", "start_time": rule.start_time, "end_time": rule.end_time, "reason": None, "source": "weekly"}
