from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.coaching import (
    analyze_checkin_trends,
    generate_coaching_prompt,
    log_daily_checkin,
    save_coaching_insight,
    get_saved_coaching_insights,
    propose_coaching_insight,
)
from core.db import CoachingInsight, DailyCheckin, create_db


def test_analyze_checkin_trends_compares_weekly_averages(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "coaching.db")))
    create_db(engine)
    as_of_date = date.today()

    with Session(engine) as session, session.begin():
        for days_ago in range(14):
            recent = days_ago < 7
            session.add(
                DailyCheckin(
                    checkin_date=as_of_date - timedelta(days=days_ago),
                    contacts=10 if recent else 5,
                    appointments_set=2,
                    demos=2 if recent else 4,
                    write_ups=1,
                    deals_closed=1,
                )
            )

    trends = analyze_checkin_trends(14, as_of_date=as_of_date, engine=engine)

    assert trends["this_week"]["checkin_count"] == 7
    assert trends["last_week"]["checkin_count"] == 7
    assert trends["metrics"]["contacts"] == {
        "this_week_avg": Decimal("10"),
        "last_week_avg": Decimal("5"),
        "direction": "up",
        "percentage_change": Decimal("100"),
    }
    assert trends["metrics"]["demos"]["direction"] == "down"
    assert trends["metrics"]["demos"]["percentage_change"] == Decimal("-50")
    engine.dispose()


def test_daily_checkin_updates_existing_date(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "checkin.db")))
    create_db(engine)
    checkin_date = date(2026, 11, 19)

    log_daily_checkin(checkin_date, 10, 2, 1, 1, 0, "First note", engine=engine)
    updated = log_daily_checkin(
        checkin_date, 12, 3, 2, 1, 1, "Updated note", engine=engine
    )

    with Session(engine) as session:
        assert session.query(DailyCheckin).count() == 1
    assert updated["contacts"] == 12
    assert updated["notes"] == "Updated note"
    engine.dispose()


def test_coaching_insights_are_proposals_until_saved(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "insights.db")))
    create_db(engine)

    proposal = propose_coaching_insight("skill", "Confirm the next step after a demo.")
    with Session(engine) as session:
        assert session.query(CoachingInsight).count() == 0

    assert proposal["status"] == "confirmation_required"
    saved = save_coaching_insight(
        proposal["category"],
        proposal["content"],
        insight_date=date(2026, 11, 19),
        engine=engine,
    )

    assert saved["approved"] is True
    assert get_saved_coaching_insights(
        1, as_of_date=date(2026, 11, 19), engine=engine
    ) == [saved]
    engine.dispose()


def test_generate_coaching_prompt_mentions_declining_metrics(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "prompt.db")))
    create_db(engine)
    as_of_date = date.today()
    with Session(engine) as session, session.begin():
        for days_ago in range(14):
            recent = days_ago < 7
            session.add(
                DailyCheckin(
                    checkin_date=as_of_date - timedelta(days=days_ago),
                    contacts=10,
                    appointments_set=2,
                    demos=2 if recent else 4,
                    write_ups=1,
                    deals_closed=1,
                )
            )

    prompt = generate_coaching_prompt(
        "weekly", as_of_date=as_of_date, engine=engine
    )

    assert "demos: down" in prompt
    assert "down 50%" in prompt
    assert "What felt different in your process this week?" in prompt
    engine.dispose()
