from datetime import date

import pandas as pd
import streamlit as st

from core.coaching import (
    CHECKIN_METRICS,
    analyze_checkin_trends,
    generate_coaching_prompt,
    get_daily_checkin,
    log_daily_checkin,
)
from core.db import create_db, get_engine


st.set_page_config(page_title="Daily Coaching | GOVINDA", layout="wide")
st.title("Daily Coaching")
st.caption(
    "A private scorecard and reflection tool. Do not include customer names or "
    "other customer-identifying information."
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


engine = get_database_engine()
today = date.today()
existing_checkin = get_daily_checkin(today, engine=engine)
st.subheader(f"Today's check-in — {today:%B} {today.day}, {today.year}")

with st.form("daily_checkin"):
    first_row = st.columns(3)
    contacts = first_row[0].number_input(
        "Contacts",
        min_value=0,
        step=1,
        value=existing_checkin["contacts"] if existing_checkin else 0,
    )
    appointments_set = first_row[1].number_input(
        "Appointments set",
        min_value=0,
        step=1,
        value=existing_checkin["appointments_set"] if existing_checkin else 0,
    )
    demos = first_row[2].number_input(
        "Demos",
        min_value=0,
        step=1,
        value=existing_checkin["demos"] if existing_checkin else 0,
    )
    second_row = st.columns(2)
    write_ups = second_row[0].number_input(
        "Write-ups",
        min_value=0,
        step=1,
        value=existing_checkin["write_ups"] if existing_checkin else 0,
    )
    deals_closed = second_row[1].number_input(
        "Deals closed",
        min_value=0,
        step=1,
        value=existing_checkin["deals_closed"] if existing_checkin else 0,
    )
    notes = st.text_area(
        "Notes",
        value=existing_checkin["notes"] if existing_checkin else "",
    )
    save_checkin = st.form_submit_button("Save Today's Check-In")

if save_checkin:
    log_daily_checkin(
        today,
        int(contacts),
        int(appointments_set),
        int(demos),
        int(write_ups),
        int(deals_closed),
        notes,
        engine=engine,
    )
    st.success("Today's check-in saved.")
    st.rerun()

st.subheader("14-day trends")
trends = analyze_checkin_trends(14, as_of_date=today, engine=engine)
trend_rows = []
for metric in CHECKIN_METRICS:
    result = trends["metrics"][metric]
    this_week = result["this_week_avg"]
    last_week = result["last_week_avg"]
    percentage = result["percentage_change"]
    trend_rows.append(
        {
            "Metric": metric.replace("_", " ").title(),
            "This week avg": "—" if this_week is None else f"{float(this_week):,.1f}",
            "Last week avg": "—" if last_week is None else f"{float(last_week):,.1f}",
            "Direction": (
                result["direction"].replace("_", " ").title()
                if percentage is None
                else f"{result['direction'].title()} ({percentage:+.1f}%)"
            ),
        }
    )
st.dataframe(pd.DataFrame(trend_rows), hide_index=True, width="stretch")
st.caption(
    f"This period: {trends['this_week']['start_date']}–{trends['this_week']['end_date']} "
    f"({trends['this_week']['checkin_count']:,} check-ins). "
    f"Previous period: {trends['last_week']['start_date']}–"
    f"{trends['last_week']['end_date']} "
    f"({trends['last_week']['checkin_count']:,} check-ins)."
)

if st.button("Talk to GOVINDA about my week"):
    st.session_state["pending_coaching_prompt"] = (
        "Coach me on my week. Review my recent check-in trends, then ask me one "
        "focused question."
    )
    st.switch_page("pages/3_Ask_Govinda.py")
