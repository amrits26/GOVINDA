from datetime import date

import streamlit as st
from core.db import create_db, get_engine

from core.sales_log import load_sales_log, summarize_sales_log


st.set_page_config(page_title="Sales Log | GOVINDA", layout="wide")
st.title("Sales Log")
st.caption(
    "Review and export saved deals. Total Pay includes selected deal pay and volume tiers "
    "recalculated over the filtered deals (plus CSI only when recorded)."
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


engine = get_database_engine()
deals = load_sales_log(engine=engine)
if not deals.empty and deals["Date"].notna().any():
    today = date.today()
    default_dates = (today.replace(day=1), today)
else:
    default_dates = (date.today().replace(day=1), date.today())

filter_columns = st.columns(4)
start_date = filter_columns[0].date_input(
    "Start Date",
    value=default_dates[0],
    key="sales_log_start_date",
)
end_date = filter_columns[1].date_input(
    "End Date",
    value=default_dates[1],
    key="sales_log_end_date",
)
deal_type = filter_columns[2].selectbox(
    "Deal Type",
    options=["All", "New", "Used"],
    key="sales_log_deal_type",
)
models = sorted(value for value in deals["Model"].dropna().unique() if value)
model = filter_columns[3].selectbox(
    "Model",
    options=["All", *models],
    key="sales_log_model",
)

if start_date > end_date:
    st.error("Start Date must be on or before End Date.")
    filtered_deals = deals.iloc[0:0]
else:
    filtered_deals = load_sales_log(
        start_date=start_date,
        end_date=end_date,
        deal_type=None if deal_type == "All" else deal_type,
        model=None if model == "All" else model,
        engine=engine,
    )

summary = summarize_sales_log(filtered_deals, engine=engine)
today = date.today()
if start_date <= today.replace(month=12, day=31) and end_date >= today.replace(month=12, day=1):
    st.info(
        "December imported packets: 7 Imperial units, 1 other-store Ford (non-counting). "
        "Team goal: 9 Imperial units; 2 Imperial packets are missing. "
        "Missing packet rows and gross figures are not invented."
    )
metrics = st.columns(5)
metrics[0].metric("Total Units", f"{summary['units']:,g}")
metrics[1].metric(
    "Total Front Gross",
    "UNVERIFIED" if summary["front_gross"] is None else f"${summary['front_gross']:,.2f}",
)
metrics[2].metric(
    "Total Back Gross",
    "UNVERIFIED" if summary["back_gross"] is None else f"${summary['back_gross']:,.2f}",
)
metrics[3].metric(
    "Total Gross",
    "UNVERIFIED" if summary["total_gross"] is None else f"${summary['total_gross']:,.2f}",
)
metrics[4].metric(
    "Total Pay",
    "UNVERIFIED" if summary["total_pay"] is None else f"${summary['total_pay']:,.2f}",
)

display_deals = filtered_deals.drop(columns=["_deal_id"], errors="ignore")
if display_deals.empty:
    if start_date <= end_date:
        st.info("No saved deals match the selected filters.")
else:
    st.dataframe(
        display_deals,
        hide_index=True,
        use_container_width=True,
        column_config={
            "Units": st.column_config.NumberColumn(format="localized"),
            "Front Gross": st.column_config.NumberColumn(format="$%.2f"),
            "Back Gross": st.column_config.NumberColumn(format="$%.2f"),
            "Total Gross": st.column_config.NumberColumn(format="$%.2f"),
            "Deal Pay": st.column_config.NumberColumn(format="$%.2f"),
        },
    )
st.download_button(
    "Download as CSV",
    data=display_deals.to_csv(index=False).encode("utf-8"),
    file_name="govinda_sales_log.csv",
    mime="text/csv",
    disabled=display_deals.empty,
)
