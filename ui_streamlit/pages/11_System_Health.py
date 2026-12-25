import importlib
import os
import sqlite3
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import streamlit as st

from core.assistant import _load_api_key


st.set_page_config(page_title="System Health | GOVINDA", layout="wide")
st.title("GOVINDA System Health")
st.caption("Local database, API configuration, module imports, and data counts.")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "data" / "govinda.db"
CORE_MODULES = (
    "core.assistant",
    "core.finance_math",
    "core.nhtsa",
    "core.pay",
    "core.gross",
    "core.tools",
    "core.memory",
    "core.rag",
    "core.reconciliation",
    "core.goals",
    "core.coaching",
    "core.inventory",
)


def inspect_database(database_path: Path) -> dict:
    if not database_path.is_file():
        return {
            "accessible": False,
            "error": "Database file does not exist.",
            "table_counts": {},
            "data_counts": {},
        }

    database_uri = f"file:{quote(database_path.resolve().as_posix(), safe='/:')}?mode=ro"
    try:
        with sqlite3.connect(database_uri, uri=True, timeout=2) as connection:
            table_names = [
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]

            def count_table(table_name: str) -> int:
                escaped_name = table_name.replace('"', '""')
                return connection.execute(
                    f'SELECT COUNT(*) FROM "{escaped_name}"'
                ).fetchone()[0]

            table_counts = {
                table_name: count_table(table_name)
                for table_name in table_names
            }
            today = pd.Timestamp.today().date().isoformat()

            def count_rows(table_name: str, where: str = "", parameters: tuple = ()) -> int:
                if table_name not in table_counts:
                    return 0
                query = f'SELECT COUNT(*) FROM "{table_name}" {where}'
                return connection.execute(query, parameters).fetchone()[0]

            data_counts = {
                "deals": count_rows("deals"),
                "deal_history": count_rows("deal_history"),
                "deal_history_imperial": count_rows(
                    "deal_history",
                    "WHERE store = ?",
                    ("imperial_chevrolet",),
                ),
                "deal_history_other_store": count_rows(
                    "deal_history",
                    "WHERE store = ?",
                    ("other_store",),
                ),
                "team_goal_snapshots": count_rows("team_goal_snapshots"),
                "active_goals": count_rows(
                    "goals",
                    "WHERE start_date <= ? AND end_date >= ?",
                    (today, today),
                ),
                "memories": count_rows("memories"),
                "inventory_vehicles": count_rows("inventory"),
            }
        return {
            "accessible": True,
            "error": None,
            "table_counts": table_counts,
            "data_counts": data_counts,
        }
    except (OSError, sqlite3.Error) as error:
        return {
            "accessible": False,
            "error": str(error),
            "table_counts": {},
            "data_counts": {},
        }


module_results = []
for module_name in CORE_MODULES:
    try:
        importlib.import_module(module_name)
    except Exception as error:
        module_results.append(
            {"Module": module_name, "Status": "Error", "Details": str(error)}
        )
    else:
        module_results.append({"Module": module_name, "Status": "OK", "Details": ""})

database_health = inspect_database(DATABASE_PATH)
try:
    api_key_loaded = bool(_load_api_key())
except (OSError, ValueError):
    api_key_loaded = False

status_columns = st.columns(3)
if database_health["accessible"]:
    status_columns[0].success("Database accessible")
else:
    status_columns[0].error("Database unavailable")
if api_key_loaded:
    status_columns[1].success("GEMINI_API_KEY loaded")
else:
    status_columns[1].error("GEMINI_API_KEY missing")
if all(item["Status"] == "OK" for item in module_results):
    status_columns[2].success("All core modules imported")
else:
    status_columns[2].error("One or more modules failed")

if not database_health["accessible"]:
    st.warning(f"Database check failed: {database_health['error']}")
else:
    data = database_health["data_counts"]
    st.subheader("Data")
    data_columns = st.columns(5)
    data_columns[0].metric("Legacy deals", f"{data['deals']:,}")
    data_columns[1].metric(
        "Imported deal_history",
        f"{data['deal_history']:,}",
    )
    data_columns[2].metric("Active goals", f"{data['active_goals']:,}")
    data_columns[3].metric("Team goal snapshots", f"{data['team_goal_snapshots']:,}")
    data_columns[4].metric(
        "Imported inventory vehicles",
        f"{data['inventory_vehicles']:,}",
    )

    st.subheader("Database table counts")
    table_rows = [
        {"Table": table_name, "Rows": f"{row_count:,}"}
        for table_name, row_count in database_health["table_counts"].items()
    ]
    st.dataframe(pd.DataFrame(table_rows), hide_index=True, width="stretch")

st.subheader("Module checks")
st.dataframe(pd.DataFrame(module_results), hide_index=True, width="stretch")
