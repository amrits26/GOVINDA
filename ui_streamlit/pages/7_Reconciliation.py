from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from core.db import CommissionReconciliation, create_db, get_engine
from core.reconciliation import get_missing_deals, reconcile_week


st.set_page_config(page_title="Reconciliation | GOVINDA", layout="wide")
st.title("Weekly Commission Reconciliation")
st.caption("Compare calculated deal pay with the office washout and check stock numbers.")


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


engine = get_database_engine()
today = date.today()
default_week_start = today - timedelta(days=today.weekday())

with st.form("weekly_reconciliation"):
    date_columns = st.columns(2)
    week_start = date_columns[0].date_input("Week start", value=default_week_start)
    week_end = date_columns[1].date_input(
        "Week end", value=default_week_start + timedelta(days=6)
    )
    actual_pay = st.number_input(
        "Actual pay from office washout",
        value=0.0,
        step=0.01,
        format="%.2f",
    )
    office_stock_numbers_text = st.text_area(
        "Office stock numbers",
        help="Paste stock numbers separated by commas or newlines.",
    )
    run_reconciliation = st.form_submit_button("Reconcile week")

if run_reconciliation:
    if week_start > week_end:
        st.error("Week start must be on or before week end.")
    else:
        office_stock_numbers = [
            number.strip()
            for number in office_stock_numbers_text.replace(",", "\n").splitlines()
            if number.strip()
        ]
        st.session_state["weekly_reconciliation_result"] = {
            "week_start": week_start,
            "week_end": week_end,
            "actual_pay": actual_pay,
            "office_stock_numbers": office_stock_numbers,
            "result": reconcile_week(week_start, week_end, actual_pay, engine=engine),
            "missing": get_missing_deals(
                week_start, week_end, office_stock_numbers, engine=engine
            ),
        }

reconciliation = st.session_state.get("weekly_reconciliation_result")
if reconciliation:
    result = reconciliation["result"]
    calculated = result["calculated"]
    actual = result["actual"]
    variance = result["variance"]
    metric_columns = st.columns(3)
    metric_columns[0].metric(
        "Calculated",
        "UNVERIFIED" if calculated is None else f"${calculated:,.2f}",
    )
    metric_columns[1].metric("Actual", f"${actual:,.2f}")
    metric_columns[2].metric(
        "Variance (actual - calculated)",
        "UNVERIFIED" if variance is None else f"${variance:,.2f}",
    )
    if result["unverified_count"]:
        st.warning(
            f"{result['unverified_count']:,} deal(s) have missing gross inputs; "
            "calculated pay and variance are unverified."
        )
    if variance is not None and variance > Decimal("50"):
        st.error(f"Variance exceeds $50.00: ${variance:,.2f}")

    st.subheader(f"Deals in week ({result['deal_count']:,})")
    deal_rows = [
        {
            "Date": deal["date"],
            "Stock Number": deal["stock_number"],
            "Model": deal["model"],
            "Individual Pay": deal["calculated_pay"],
        }
        for deal in result["deals"]
    ]
    if deal_rows:
        st.dataframe(
            pd.DataFrame(deal_rows),
            hide_index=True,
            width="stretch",
            column_config={
                "Individual Pay": st.column_config.NumberColumn(format="$%.2f"),
            },
        )
    else:
        st.info("No deals found in the selected date range.")
    with st.expander("Deal calculation audit trails"):
        for deal in result["deals"]:
            calculated_pay = deal["calculated_pay"]
            pay_label = (
                "UNVERIFIED"
                if calculated_pay is None
                else f"${calculated_pay:,.2f}"
            )
            st.markdown(
                f"**{deal['stock_number'] or 'No stock number'} — "
                f"{pay_label}**"
            )
            for line in deal["audit_trail"]:
                st.write(f"- {line}")

    st.subheader("Missing from Office")
    missing_from_office = [
        item for item in reconciliation["missing"] if item["missing_from"] == "office"
    ]
    if missing_from_office:
        st.dataframe(
            pd.DataFrame(missing_from_office, columns=["stock_number", "deal_id", "deal_date", "model"]),
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("No deals are missing from the office list.")
    st.subheader("Missing from GOVINDA")
    missing_from_govinda = [
        {"stock_number": item["stock_number"]}
        for item in reconciliation["missing"]
        if item["missing_from"] == "govinda"
    ]
    if missing_from_govinda:
        st.dataframe(
            pd.DataFrame(missing_from_govinda, columns=["stock_number"]),
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("No office stock numbers are missing from GOVINDA.")

    reconciliation_notes = st.text_area("Reconciliation notes", key="reconciliation_notes")
    if st.button(
        "Save Reconciliation",
        disabled=calculated is None or variance is None,
    ):
        with Session(engine) as session, session.begin():
            session.add(
                CommissionReconciliation(
                    week_start=reconciliation["week_start"],
                    week_end=reconciliation["week_end"],
                    calculated_pay=calculated,
                    actual_pay_from_office=actual,
                    variance=variance,
                    notes=reconciliation_notes.strip() or None,
                )
            )
        st.success("Reconciliation saved.")
