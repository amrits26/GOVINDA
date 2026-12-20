from datetime import date
from decimal import Decimal

import streamlit as st
from sqlalchemy.orm import Session

from core.config import load_config
from core.db import Deal, PayComponent, create_db, get_engine
from core.gross import calculate_monthly_gross
from core.goals import calculate_goal_progress, get_active_goal
from core.pay import calculate_monthly_pay


st.set_page_config(page_title="GOVINDA Command Center", layout="wide")
st.markdown(
    """
    <style>
    .stApp {
        background:
            radial-gradient(ellipse at 82% 0%, rgba(0, 187, 255, 0.13), transparent 34%),
            linear-gradient(145deg, #07111f 0%, #081522 48%, #040a12 100%);
        color: #e6f4ff;
    }
    [data-testid="stHeader"] { background: rgba(5, 12, 21, 0.72); }
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0b1c2d 0%, #07111d 100%);
        border-right: 1px solid rgba(0, 204, 255, 0.18);
    }
    .block-container { padding-top: 2rem; }
    h1, h2, h3 { color: #ecf8ff; }
    [data-testid="stMetric"] {
        background: linear-gradient(145deg, rgba(14, 35, 54, 0.94), rgba(7, 20, 33, 0.96));
        border: 1px solid rgba(0, 196, 255, 0.28);
        border-radius: 16px;
        padding: 1rem 1.25rem;
        box-shadow: 0 8px 28px rgba(0, 0, 0, 0.22);
    }
    [data-testid="stMetricLabel"] { color: #9dc8df; }
    [data-testid="stMetricValue"] { color: #5de1ff; }
    [data-testid="stProgressBar"] > div > div {
        background: linear-gradient(90deg, #00a8ff, #45f2d0);
    }
    [data-testid="stDataFrame"] {
        border: 1px solid rgba(0, 196, 255, 0.2);
        border-radius: 12px;
        overflow: hidden;
    }
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("GOVINDA | COMMAND CENTER")
st.caption("IMPERIAL CHEVROLET  /  SALES PERFORMANCE  /  LIVE MONTH-TO-DATE")


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


def format_money(value: Decimal) -> str:
    return f"${value:,.2f}"


config = load_config()
engine = get_database_engine()
today = date.today()
month_start = today.replace(day=1)
pay_period = today.strftime("%Y-%m")
monthly_csi_gate_met = st.checkbox(
    "Monthly CSI gate met",
    help="Mark this only when the pay-plan monthly CSI condition is met. This selection is not saved.",
)

with Session(engine) as session:
    deals = (
        session.query(Deal)
        .filter(Deal.deal_date >= month_start, Deal.deal_date <= today)
        .all()
    )
    pay_components = (
        session.query(PayComponent)
        .join(Deal, PayComponent.deal_id == Deal.id)
        .filter(
            PayComponent.pay_period == pay_period,
            Deal.deal_date >= month_start,
            Deal.deal_date <= today,
        )
        .all()
    )
    recent_deals = (
        session.query(Deal)
        .order_by(Deal.deal_date.desc(), Deal.id.desc())
        .limit(5)
        .all()
    )

mtd_gross_result = calculate_monthly_gross(
    [deal.total_gross for deal in deals if deal.total_gross is not None]
)
mtd_deal_pay = [
    component.amount
    for component in pay_components
    if component.component_name not in {"units", "csi_bonus", "volume_bonus"}
    and component.amount is not None
]
mtd_units = [
    component.amount
    for component in pay_components
    if component.component_name == "units" and component.amount is not None
]
mtd_pay_result = calculate_monthly_pay(
    mtd_deal_pay,
    mtd_units,
    config["pay_plan"]["volume_bonus_tiers"],
    csi_gate_met=monthly_csi_gate_met,
    csi_bonus=config["pay_plan"]["csi_bonus"],
)

st.subheader("Month-to-date performance")
metric_columns = st.columns(3)
metric_columns[0].metric("MTD units", f"{mtd_pay_result['units_total']:,g}")
metric_columns[1].metric(
    "MTD total gross",
    format_money(mtd_gross_result["monthly_gross"]),
)
metric_columns[2].metric("MTD pay", format_money(mtd_pay_result["pay_total"]))

monthly_goal = get_active_goal("monthly", engine=engine)
if monthly_goal is not None:
    monthly_progress = calculate_goal_progress(
        monthly_goal["id"], today, engine=engine
    )
    primary_metric = next(
        (
            metric
            for metric in ("units", "gross", "pay")
            if monthly_progress["target"][metric] > 0
        ),
        None,
    )
    st.subheader("This Month's Goal")
    if primary_metric is None:
        st.progress(0.0)
        st.caption("No positive target has been set for this goal.")
    else:
        target = monthly_progress["target"][primary_metric]
        actual = monthly_progress["actual"][primary_metric]
        progress_percent = monthly_progress["pace_percent"][primary_metric]
        st.progress(min(1.0, max(0.0, float(actual / target))))
        if primary_metric == "units":
            progress_text = (
                f"{actual:,g} / {target:,g} units ({progress_percent:.1f}%)"
            )
        else:
            progress_text = (
                f"{format_money(actual)} / {format_money(target)} "
                f"({progress_percent:.1f}%)"
            )
        status = "On track" if monthly_progress["on_track"] else "Behind pace"
        st.caption(f"{progress_text} · {status}")

tiers = sorted(
    config["pay_plan"]["volume_bonus_tiers"],
    key=lambda tier: float(tier["units"]),
)
current_units = Decimal(str(mtd_pay_result["units_total"]))
next_tiers = [
    tier for tier in tiers if Decimal(str(tier["units"])) > current_units
]
st.subheader("Monthly volume bonus")
if next_tiers:
    target_units = Decimal(str(next_tiers[0]["units"]))
    progress = min(1.0, float(current_units / target_units))
    st.progress(progress)
    st.caption(
        f"{current_units:,g} of {target_units:,g} units toward the next "
        f"${float(next_tiers[0]['bonus']):,.2f} tier."
    )
elif tiers:
    top_tier = tiers[-1]
    st.progress(1.0)
    st.caption(
        f"Top tier reached at {float(top_tier['units']):,g} units "
        f"(${float(top_tier['bonus']):,.2f} volume bonus); "
        f"current total: {current_units:,g} units."
    )
else:
    st.progress(0.0)
    st.caption("No volume bonus tiers are configured.")

st.subheader("Recent deals")
if recent_deals:
    st.dataframe(
        [
            {
                "Date": deal.deal_date,
                "Stock": deal.stock_number,
                "Customer nickname": deal.customer_id,
                "Vehicle": " ".join(
                    str(value)
                    for value in (deal.year, deal.make, deal.model, deal.trim)
                    if value
                ),
                "Total gross": format_money(Decimal(str(deal.total_gross or 0))),
            }
            for deal in recent_deals
        ],
        hide_index=True,
        use_container_width=True,
    )
else:
    st.info("No saved deals yet.")

with st.expander("MTD calculation audit"):
    st.write("Gross")
    for audit_line in mtd_gross_result["audit_trail"]:
        st.write(f"- {audit_line}")
    st.write("Pay")
    for audit_line in mtd_pay_result["audit_trail"]:
        st.write(f"- {audit_line}")
