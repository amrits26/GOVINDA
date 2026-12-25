import calendar
from datetime import date, timedelta

import streamlit as st
from sqlalchemy.orm import Session

from core.assistant import run_govinda_agent
from core.db import (
    TeamGoalSnapshot,
    create_db,
    get_engine,
)
from core.notes import add_note, archive_note, list_notes, update_note
from core.pending import add_pending_deal, archive_pending_deal, list_pending_deals, update_pending_deal
from core.sales_log import load_sales_log
from core.schedule import (
    add_schedule_override,
    get_schedule_for_date,
    month_calendar_weeks,
    seed_schedule,
)


st.set_page_config(page_title="Home | GOVINDA", layout="wide")

st.markdown(
    """
    <style>
    html { scroll-behavior: smooth; }
    .stApp {
      background: radial-gradient(ellipse at 82% 0%, rgba(34,211,238,.10), transparent 36%),
                  linear-gradient(145deg,#0a0f1a,#0b1220 48%,#070b12);
      color:#e2e8f0;
    }
    [data-testid="stSidebar"] { background:linear-gradient(180deg,#0b1c2d,#07111d); border-right:1px solid rgba(56,189,248,.18); }
    [data-testid="stHeader"] { background:rgba(5,12,21,.72); }
    [data-testid="stDataFrame"], .govinda-panel {
      background:rgba(15,23,42,.72)!important; border:1px solid rgba(56,189,248,.18);
      border-radius:14px; box-shadow:0 8px 28px rgba(0,0,0,.18); backdrop-filter:blur(10px);
    }
    [data-testid="stMetric"] { background:rgba(15,23,42,.72); border:1px solid rgba(56,189,248,.18); border-radius:14px; }
    [data-testid="stMetricValue"] { color:#22d3ee; font-family:ui-monospace,Consolas,monospace; }
    .govinda-hero { padding:1.25rem 0 1rem; }
    .govinda-chipbar { position:sticky; top:.5rem; z-index:20; padding:.55rem 0; background:rgba(7,11,18,.82); backdrop-filter:blur(12px); }
    .govinda-chip { display:inline-block; margin:.15rem .25rem; padding:.38rem .72rem; border:1px solid rgba(34,211,238,.28); border-radius:999px; color:#e2e8f0!important; text-decoration:none; background:rgba(15,23,42,.72); }
    .govinda-section { scroll-margin-top:5.5rem; padding:1.15rem 0 1.6rem; }
    .govinda-warn { color:#fbbf24; }
    .govinda-calendar { display:grid; grid-template-columns:repeat(7,1fr); gap:.35rem; }
    .govinda-day { min-height:82px; padding:.45rem; border:1px solid rgba(148,163,184,.16); border-radius:10px; background:rgba(15,23,42,.64); }
    .govinda-day-work { border-color:rgba(52,211,153,.38); }
    .govinda-day-off { border-color:rgba(248,113,113,.24); }
    .govinda-day-empty { min-height:82px; border:0; background:transparent; }
    .govinda-today { outline:2px solid #22d3ee; }
    #MainMenu, footer { visibility:hidden; }
    </style>
    <div class="govinda-chipbar">
      <a class="govinda-chip" href="#overview">Overview</a>
      <a class="govinda-chip" href="#sales">Sales</a>
      <a class="govinda-chip" href="#pending">Pending</a>
      <a class="govinda-chip" href="#notes">Notes</a>
      <a class="govinda-chip" href="#calendar">Calendar</a>
      <a class="govinda-chip" href="#coaching">Improvement</a>
      <a class="govinda-chip" href="#team">Team</a>
      <a class="govinda-chip" href="#ai">AI Chat</a>
      <a class="govinda-chip" href="#system">System</a>
    </div>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    seed_schedule(engine)
    return engine


engine = get_database_engine()
today = date.today()

st.markdown('<div id="overview" class="govinda-section govinda-hero"></div>', unsafe_allow_html=True)
st.title("GOVINDA Command Center")
st.caption("Imperial Chevrolet · Live local command view")

schedule_today = get_schedule_for_date(today, engine=engine)
schedule_text = (
    f"{schedule_today['start_time']}–{schedule_today['end_time']}"
    if schedule_today["status"] == "working"
    else "OFF"
)
with engine.connect() as connection:
    history_count = connection.exec_driver_sql(
        "SELECT COUNT(*) FROM deal_history"
    ).scalar() if connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='deal_history'"
    ).fetchone() else 0
    payroll_count = connection.exec_driver_sql(
        "SELECT COUNT(*) FROM pay_periods"
    ).scalar() if connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pay_periods'"
    ).fetchone() else 0
    snapshot_count = connection.exec_driver_sql(
        "SELECT COUNT(*) FROM team_goal_snapshots"
    ).scalar() if connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_goal_snapshots'"
    ).fetchone() else 0

kpis = st.columns(4)
kpis[0].metric("December Imperial", "7 / 9", "-2 missing")
kpis[1].metric("Imported deals", f"{history_count}")
kpis[2].metric("Team snapshots", f"{snapshot_count}")
kpis[3].metric("Payroll periods", f"{payroll_count}")
st.caption(f"Today: {schedule_text} · Schedule source: {schedule_today['source']}")
mtd = st.columns(3)
mtd[0].metric("MTD units", "7 Imperial")
mtd[1].metric("MTD total gross", "Unavailable")
mtd[2].metric("MTD pay", "Unavailable")
st.progress(min(1.0, 7 / 9))

st.markdown('<div id="sales" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("Sales")
december_start = date(2026, 12, 1)
december_end = date(2026, 12, 31)
sales = load_sales_log(
    start_date=december_start,
    end_date=december_end,
    engine=engine,
)
summary_columns = st.columns(3)
summary_columns[0].metric("December imported units", "7")
summary_columns[1].metric("Other-store Ford", "1")
summary_columns[2].metric("Missing Imperial packets", "2")
st.warning("December gross is unavailable on imported packet rows; no gross override is inferred.")
if sales.empty:
    st.info("No December saved or imported deals match.")
else:
    display = sales.drop(columns=["_deal_id"], errors="ignore")
    st.dataframe(display, hide_index=True, use_container_width=True)

st.markdown('<div id="pending" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("Pending Deals")
pending = list_pending_deals(engine=engine)
if pending:
    for item in pending:
        with st.container(border=True):
            st.write(f"**{item['model'] or 'Unspecified model'}** · {item['stage'].title()}")
            st.caption(item["note"] or "No note")
            with st.expander("Edit", expanded=False):
                with st.form(f"edit_pending_{item['id']}"):
                    edit_stock = st.text_input("Stock number", value=item["stock_no"] or "")
                    edit_vin = st.text_input("VIN", value=item["vin"] or "")
                    edit_model = st.text_input("Model", value=item["model"] or "")
                    edit_stage = st.selectbox(
                        "Stage",
                        ["pending", "ordered", "financing", "delivered", "canceled"],
                        index=["pending", "ordered", "financing", "delivered", "canceled"].index(item["stage"]),
                    )
                    edit_expected = st.date_input(
                        "Expected date",
                        value=date.fromisoformat(item["expected_date"]) if item["expected_date"] else None,
                    )
                    edit_note = st.text_area("Note", value=item["note"] or "")
                    if st.form_submit_button("Save Changes"):
                        update_pending_deal(
                            item["id"],
                            stock_no=edit_stock,
                            vin=edit_vin,
                            model=edit_model,
                            stage=edit_stage,
                            expected_date=edit_expected,
                            note=edit_note,
                            engine=engine,
                        )
                        st.success("Pending deal updated.")
                        st.rerun()
            if st.button("Archive", key=f"archive_pending_{item['id']}"):
                archive_pending_deal(item["id"], engine=engine)
                st.rerun()
else:
    st.info("No active pending deals.")
with st.expander("Add pending deal"):
    with st.form("add_pending"):
        cols = st.columns(3)
        stock_no = cols[0].text_input("Stock number")
        vin = cols[1].text_input("VIN")
        model = cols[2].text_input("Model")
        stage = st.selectbox("Stage", ["pending", "ordered", "financing", "delivered", "canceled"])
        expected_date = st.date_input("Expected date", value=None)
        note = st.text_area("Note")
        if st.form_submit_button("Save Pending Deal"):
            try:
                add_pending_deal(
                    stock_no=stock_no,
                    vin=vin,
                    model=model,
                    stage=stage,
                    expected_date=expected_date,
                    note=note,
                    engine=engine,
                )
            except ValueError as error:
                st.error(str(error))
            else:
                st.success("Pending deal saved.")
                st.rerun()

st.markdown('<div id="notes" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("Notes")
notes = list_notes(engine=engine)
if notes:
    for item in notes:
        with st.container(border=True):
            st.write(f"**{item['title'] or 'Untitled'}**")
            st.write(item["body"])
            with st.expander("Edit", expanded=False):
                with st.form(f"edit_note_{item['id']}"):
                    edit_title = st.text_input("Title", value=item["title"] or "")
                    edit_body = st.text_area("Body", value=item["body"])
                    edit_category = st.selectbox(
                        "Category",
                        ["general", "sales", "schedule", "follow-up"],
                        index=["general", "sales", "schedule", "follow-up"].index(item["category"]),
                    )
                    edit_pinned = st.checkbox("Pinned", value=item["pinned"])
                    edit_date = st.date_input(
                        "Note date",
                        value=date.fromisoformat(item["note_date"]) if item["note_date"] else today,
                    )
                    if st.form_submit_button("Save Changes"):
                        try:
                            update_note(
                                item["id"],
                                title=edit_title,
                                body=edit_body,
                                category=edit_category,
                                pinned=edit_pinned,
                                note_date=edit_date,
                                engine=engine,
                            )
                        except ValueError as error:
                            st.error(str(error))
                        else:
                            st.success("Note updated.")
                            st.rerun()
            if st.button("Archive", key=f"archive_note_{item['id']}"):
                archive_note(item["id"], engine=engine)
                st.rerun()
else:
    st.info("No active notes.")
with st.expander("Add note"):
    with st.form("add_note"):
        title = st.text_input("Title")
        body = st.text_area("Body")
        category = st.selectbox("Category", ["general", "sales", "schedule", "follow-up"])
        pinned = st.checkbox("Pinned")
        note_date = st.date_input("Note date", value=today)
        if st.form_submit_button("Save Note"):
            try:
                add_note(
                    title=title,
                    body=body,
                    category=category,
                    pinned=pinned,
                    note_date=note_date,
                    engine=engine,
                )
            except ValueError as error:
                st.error(str(error))
            else:
                st.success("Note saved.")
                st.rerun()

st.markdown('<div id="calendar" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("Work Calendar")
calendar_month = st.session_state.setdefault("home_calendar_month", today.replace(day=1))
nav = st.columns([1, 3, 1])
if nav[0].button("Previous"):
    calendar_month = (calendar_month.replace(day=1) - timedelta(days=1)).replace(day=1)
    st.session_state["home_calendar_month"] = calendar_month
if nav[2].button("Next"):
    calendar_month = (calendar_month.replace(day=28) + timedelta(days=4)).replace(day=1)
    st.session_state["home_calendar_month"] = calendar_month
nav[1].markdown(f"### {calendar_month:%B %Y}")

weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
st.markdown('<div class="govinda-calendar">' + "".join(f"<div><b>{day}</b></div>" for day in weekdays) + "</div>", unsafe_allow_html=True)
month_calendar = month_calendar_weeks(calendar_month.year, calendar_month.month)
html = ['<div class="govinda-calendar">']
for week in month_calendar:
    for day in week:
        if day.month != calendar_month.month:
            html.append('<div class="govinda-day-empty"></div>')
            continue
        status = get_schedule_for_date(day, engine=engine)
        working = status["status"] == "working"
        classes = "govinda-day govinda-day-work" if working else "govinda-day govinda-day-off"
        if day == today:
            classes += " govinda-today"
        label = f"Working {status['start_time']}–{status['end_time']}" if working else "OFF"
        reason = f"<br><small>{status['reason']}</small>" if status["reason"] else ""
        html.append(f'<div class="{classes}"><b>{day.day}</b><br><small>{label}</small>{reason}</div>')
html.append("</div>")
st.markdown("".join(html), unsafe_allow_html=True)

with st.expander("Add schedule override"):
    with st.form("add_schedule_override"):
        override_date = st.date_input("Date", value=today)
        is_off = st.checkbox("Mark as OFF")
        start_time = st.text_input("Start time", value="09:00", disabled=is_off)
        end_time = st.text_input("End time", value="17:00", disabled=is_off)
        reason = st.text_input("Reason")
        if st.form_submit_button("Save Override"):
            add_schedule_override(
                override_date,
                start_time=None if is_off else start_time,
                end_time=None if is_off else end_time,
                is_off=is_off,
                reason=reason,
                engine=engine,
            )
            st.success("Schedule override saved.")
            st.rerun()

st.markdown('<div id="coaching" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("Improvement")
for focus in (
    "Missing 2 Imperial packets remain unimported.",
    "8 imported packet rows have missing front gross.",
    "December reconciliation is unverified.",
    "26 pay lines remain intentionally NULL.",
):
    st.write(f"- {focus}")

st.markdown('<div id="team" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("Team / Goals")
with Session(engine) as session:
    team_rows = (
        session.query(TeamGoalSnapshot)
        .filter(TeamGoalSnapshot.snapshot_month == "2026-12")
        .all()
    )
my_row = next((row for row in team_rows if row.rep_alias == "YOU"), None)
if my_row:
    st.info(
        f"YOU: {my_row.units} units, tied rank #{my_row.rank_position}; "
        "team median 6; top-quartile cutoff 7."
    )
st.caption("Gross metrics unavailable.")

st.markdown('<div id="ai" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("AI Chat")
prompt = st.text_area("Ask GOVINDA", key="home_ai_prompt")
if st.button("Send", key="home_ai_send"):
    if prompt.strip():
        with st.spinner("GOVINDA is responding..."):
            result = run_govinda_agent(prompt.strip(), st.session_state.get("chat_messages", []))
        st.write(result["response"])
st.markdown("[Open full Ask GOVINDA](pages/3_Ask_Govinda.py)")

st.markdown('<div id="system" class="govinda-section"></div>', unsafe_allow_html=True)
st.subheader("System")
health = st.columns(3)
health[0].success("Database accessible")
health[1].success("Local modules loaded")
health[2].info("Gemini status checked on full Ask GOVINDA page")
