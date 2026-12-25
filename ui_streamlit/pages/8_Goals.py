import calendar
import math
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from core.db import GoalProgressSnapshot, TeamGoalSnapshot, create_db, get_engine
from core.goals import (
    GOAL_HORIZONS,
    calculate_goal_progress,
    create_goal,
    get_active_goal,
)

st.set_page_config(page_title="Goals | GOVINDA", layout="wide")
st.title("Sales Goals")
st.caption("Set targets and track actual units, gross, and pay against linear pace.")


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


def horizon_dates(horizon: str, today: date) -> tuple[date, date]:
    if horizon == "daily":
        return today, today
    if horizon == "weekly":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    if horizon == "monthly":
        start = today.replace(day=1)
        end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
        return start, end
    return date(today.year, 1, 1), date(today.year, 12, 31)


def format_metric(metric: str, value: Optional[Decimal]) -> str:
    if value is None:
        return "UNVERIFIED"
    if metric == "units":
        return f"{value:,g}"
    return f"${value:,.2f}"


engine = get_database_engine()
today = date.today()
with Session(engine) as session:
    team_rows = (
        session.query(TeamGoalSnapshot)
        .filter(TeamGoalSnapshot.snapshot_month == "2026-12")
        .all()
    )
if team_rows:
    st.subheader("December 2026 team benchmark")
    my_row = next((row for row in team_rows if row.rep_alias == "YOU"), None)
    units = [row.units for row in team_rows]
    median_units = float(pd.Series(units).median())
    ordered_units = sorted(units)
    cutoff_index = math.ceil(0.75 * len(ordered_units)) - 1
    top_quartile = ordered_units[max(0, cutoff_index)]
    if my_row:
        st.info(
            f"YOU: {my_row.units} units, tied rank #{my_row.rank_position}. "
            f"Team median: {median_units:g}; top-quartile cutoff: {top_quartile:g}. "
            "Gross metrics unavailable."
        )
        st.markdown("[Read the December benchmark](/docs/TEAM_BENCHMARK.md)")
horizon = st.selectbox(
    "Goal horizon",
    options=GOAL_HORIZONS,
    format_func=str.title,
)
default_start, default_end = horizon_dates(horizon, today)

with st.form("create_goal"):
    st.subheader(f"Create {horizon} goal")
    date_columns = st.columns(2)
    start_date = date_columns[0].date_input("Start date", value=default_start)
    end_date = date_columns[1].date_input("End date", value=default_end)
    target_columns = st.columns(3)
    target_units = target_columns[0].number_input(
        "Target units", min_value=0.0, value=9.0 if horizon == "monthly" else 0.0, step=0.5
    )
    target_gross = target_columns[1].number_input(
        "Target gross ($)", min_value=0.0, value=0.0, step=100.0
    )
    target_pay = target_columns[2].number_input(
        "Target pay ($)", min_value=0.0, value=0.0, step=100.0
    )
    notes = st.text_area("Notes")
    create_clicked = st.form_submit_button("Create Goal")

if create_clicked:
    if start_date > end_date:
        st.error("Start date must be on or before end date.")
    elif target_units == 0 and target_gross == 0 and target_pay == 0:
        st.error("Set at least one positive unit, gross, or pay target.")
    else:
        create_goal(
            horizon,
            target_units,
            target_gross,
            target_pay,
            start_date,
            end_date,
            notes=notes.strip() or None,
            engine=engine,
        )
        st.success(f"{horizon.title()} goal created.")

goals = {}
progress_by_horizon = {}
for goal_horizon in GOAL_HORIZONS:
    goal = get_active_goal(goal_horizon, engine=engine)
    goals[goal_horizon] = goal
    if goal is not None:
        progress_by_horizon[goal_horizon] = calculate_goal_progress(
            goal["id"], today, engine=engine
        )

st.subheader("Goal progress")
cards = st.columns(2)
for index, goal_horizon in enumerate(GOAL_HORIZONS):
    with cards[index % 2]:
        with st.container(border=True):
            st.markdown(f"### {goal_horizon.title()}")
            goal = goals[goal_horizon]
            if goal is None:
                st.info("No goal set.")
                continue

            progress = progress_by_horizon[goal_horizon]
            if progress["on_track"] is None:
                st.warning("Progress is partially unverified because gross/pay inputs are missing.")
            elif progress["on_track"]:
                st.success("On track")
            else:
                st.error("Behind pace")
            st.caption(
                f"{goal['start_date']:%b} {goal['start_date'].day}, "
                f"{goal['start_date'].year} – {goal['end_date']:%b} "
                f"{goal['end_date'].day}, {goal['end_date'].year}"
            )
            st.caption(f"{progress['days_remaining']:,} days remaining")
            for metric, label in (
                ("units", "Units"),
                ("gross", "Gross"),
                ("pay", "Pay"),
            ):
                target = progress["target"][metric]
                actual = progress["actual"][metric]
                percent = progress["pace_percent"][metric]
                percent_label = "—" if percent is None else f"{percent:.1f}%"
                st.write(
                    f"**{label}:** {format_metric(metric, actual)} / "
                    f"{format_metric(metric, target)} ({percent_label})"
                )
                if target > 0 and actual is not None:
                    st.progress(min(1.0, max(0.0, float(actual / target))))

trend_goals = {
    goal["id"]: f"{horizon.title()} ({goal['start_date']} – {goal['end_date']})"
    for horizon, goal in goals.items()
    if goal is not None
}
if trend_goals:
    with Session(engine) as session:
        snapshots = (
            session.query(GoalProgressSnapshot)
            .filter(GoalProgressSnapshot.goal_id.in_(trend_goals))
            .order_by(GoalProgressSnapshot.snapshot_date)
            .all()
        )
    if snapshots:
        st.subheader("Progress trend")
        selected_goal_id = st.selectbox(
            "Goal",
            options=list(trend_goals),
            format_func=lambda goal_id: trend_goals[goal_id],
        )
        chart_rows = [
            {
                "Date": snapshot.snapshot_date,
                "Units": float(snapshot.actual_units),
                "Gross": float(snapshot.actual_gross),
                "Pay": float(snapshot.actual_pay),
            }
            for snapshot in snapshots
            if snapshot.goal_id == selected_goal_id
        ]
        if chart_rows:
            st.line_chart(pd.DataFrame(chart_rows).set_index("Date"), width="stretch")
    else:
        st.info("Progress history will appear here as goal snapshots are recorded.")
else:
    st.info("Create a goal to start tracking progress and build a trend chart.")
