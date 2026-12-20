from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import streamlit as st

from core.db import create_db, get_engine
from core.inventory import fetch_recommendations, import_inventory_csv, search_inventory


st.set_page_config(page_title="Inventory | GOVINDA", layout="wide")
st.title("Imperial Chevrolet Inventory")
st.caption(
    "Inventory is sourced only from a user-provided CSV or the public recommendation "
    "endpoint. Web recommendations are best-effort and are not saved locally."
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


engine = get_database_engine()
st.subheader("Import inventory CSV")
uploaded_file = st.file_uploader(
    "Upload a DMS or website-admin CSV export",
    type=["csv"],
)

preview = None
if uploaded_file is not None:
    file_bytes = uploaded_file.getvalue()
    try:
        preview = pd.read_csv(
            BytesIO(file_bytes),
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
        )
    except (UnicodeDecodeError, pd.errors.ParserError, ValueError) as error:
        st.error(f"CSV preview failed: {error}")
    else:
        st.caption("Preview of the parsed CSV columns and first 25 rows.")
        st.dataframe(preview.head(25), hide_index=True, width="stretch")
        if st.button("Confirm Import", disabled=preview.empty):
            with TemporaryDirectory() as temporary_directory:
                csv_path = Path(temporary_directory) / "inventory.csv"
                csv_path.write_bytes(file_bytes)
                result = import_inventory_csv(str(csv_path), engine=engine)
            summary_columns = st.columns(3)
            summary_columns[0].metric("Imported", f"{result['imported']:,}")
            summary_columns[1].metric("Updated", f"{result['updated']:,}")
            summary_columns[2].metric("Skipped", f"{result['skipped']:,}")
            if result["errors"]:
                st.warning("Some rows could not be imported.")
                for error in result["errors"]:
                    st.write(f"- {error}")
            else:
                st.success("Inventory import completed.")

st.subheader("Try public recommendations")
if st.button("Try Web Fetch"):
    try:
        recommendations = fetch_recommendations()
    except Exception:
        st.error(
            "Public recommendations could not be loaded. "
            "Check your connection and retry."
        )
    else:
        if not recommendations:
            st.info("No vehicles were returned by the public recommendation feed.")
        else:
            st.dataframe(
                pd.DataFrame(recommendations),
                hide_index=True,
                width="stretch",
                column_config={
                    "price": st.column_config.NumberColumn(format="$%.2f"),
                },
            )

st.subheader("Imported inventory")
all_vehicles = search_inventory(engine=engine)
if not all_vehicles:
    st.info("No imported inventory yet. Upload a CSV to populate this list.")
stale_cutoff = datetime.now(timezone.utc) - timedelta(days=7)
stale_count = 0
for vehicle in all_vehicles:
    last_seen_at = vehicle["last_seen_at"]
    if last_seen_at is not None:
        if last_seen_at.tzinfo is None:
            last_seen_at = last_seen_at.replace(tzinfo=timezone.utc)
        if last_seen_at < stale_cutoff:
            stale_count += 1
st.metric("Stale inventory (last seen over 7 days ago)", f"{stale_count:,}")

filters = st.columns(4)
makes = sorted({vehicle["make"] for vehicle in all_vehicles if vehicle["make"]})
models = sorted({vehicle["model"] for vehicle in all_vehicles if vehicle["model"]})
make = filters[0].selectbox("Make", options=["All", *makes])
model = filters[1].selectbox("Model", options=["All", *models])
condition = filters[2].selectbox("Condition", options=["All", "New", "Used"])
max_price = filters[3].number_input(
    "Maximum price (optional)",
    min_value=0.0,
    value=None,
    step=1000.0,
)

vehicles = search_inventory(
    make=None if make == "All" else make,
    model=None if model == "All" else model,
    condition=None if condition == "All" else condition.casefold(),
    max_price=max_price,
    engine=engine,
)
table_rows = [
    {
        "Stock Number": vehicle["stock_number"],
        "Year": vehicle["year"],
        "Make": vehicle["make"],
        "Model": vehicle["model"],
        "Trim": vehicle["trim"],
        "Condition": vehicle["condition"],
        "Price": vehicle["price"],
        "Mileage": vehicle["mileage"],
        "Exterior Color": vehicle["exterior_color"],
        "Days on Lot": vehicle["days_on_lot"],
        "Source": vehicle["source"],
        "Last Seen": vehicle["last_seen_at"],
    }
    for vehicle in vehicles
]
if table_rows:
    st.dataframe(
        pd.DataFrame(table_rows),
        hide_index=True,
        width="stretch",
        column_config={
            "Price": st.column_config.NumberColumn(format="$%.2f"),
            "Mileage": st.column_config.NumberColumn(format="localized"),
            "Days on Lot": st.column_config.NumberColumn(format="localized"),
        },
    )
elif all_vehicles:
    st.info("No vehicles match the selected filters.")
