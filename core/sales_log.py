"""Queries and summaries used by the local sales log."""

from datetime import date
from decimal import Decimal
from typing import Optional

import pandas as pd
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.config import load_config
from core.db import Deal, PayComponent, create_db, get_engine
from core.pay import calculate_monthly_pay


DEAL_PAY_EXCLUDED_COMPONENTS = {"units", "csi_bonus", "volume_bonus"}


def load_sales_log(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    deal_type: Optional[str] = None,
    model: Optional[str] = None,
    *,
    engine: Optional[Engine] = None,
) -> pd.DataFrame:
    """Return legacy deals and reviewed packet imports, filtered by sale date."""
    engine = engine or get_engine()
    create_db(engine)
    legacy_rows = []
    with Session(engine) as session:
        query = session.query(Deal)
        if start_date is not None:
            query = query.filter(Deal.deal_date >= start_date)
        if end_date is not None:
            query = query.filter(Deal.deal_date <= end_date)
        if deal_type:
            query = query.filter(Deal.deal_type == deal_type)
        if model:
            query = query.filter(Deal.model == model)
        query = query.order_by(Deal.deal_date.desc(), Deal.id.desc())
        deals = pd.read_sql(query.statement, session.connection())
        deal_ids = deals["id"].tolist()
        components = (
            session.query(PayComponent)
            .filter(PayComponent.deal_id.in_(deal_ids))
            .all()
            if deal_ids
            else []
        )

    components_by_deal: dict[int, list[PayComponent]] = {}
    for component in components:
        if component.deal_id is not None:
            components_by_deal.setdefault(component.deal_id, []).append(component)

    legacy_rows = []
    for _, deal in deals.iterrows():
        deal_id = int(deal["id"])
        deal_components = components_by_deal.get(deal_id, [])
        units = sum(
            (
                component.amount or Decimal("0")
                for component in deal_components
                if component.component_name == "units"
            ),
            Decimal("0"),
        )
        deal_pay = sum(
            (
                component.amount or Decimal("0")
                for component in deal_components
                if component.component_name not in DEAL_PAY_EXCLUDED_COMPONENTS
            ),
            Decimal("0"),
        )
        legacy_rows.append(
            {
                "Date": deal["deal_date"],
                "Stock Number": deal["stock_number"],
                "Year": deal["year"],
                "Model": deal["model"],
                "Deal Type": deal["deal_type"],
                "Source": "Manual/Demo",
                "Store": "Imperial Chevrolet" if deal["deal_type"] else "",
                "Units": float(units),
                "Front Gross": (
                    None if pd.isna(deal["front_gross"]) else float(deal["front_gross"])
                ),
                "Back Gross": (
                    None if pd.isna(deal["back_gross"]) else float(deal["back_gross"])
                ),
                "Total Gross": (
                    None if pd.isna(deal["total_gross"]) else float(deal["total_gross"])
                ),
                "Deal Pay": (
                    None
                    if any(
                        pd.isna(deal[field_name])
                        for field_name in ("front_gross", "back_gross", "total_gross")
                    )
                    else float(deal_pay)
                ),
                "_deal_id": deal_id,
            }
        )

    imported_rows = []
    with engine.connect() as connection:
        table_exists = connection.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='deal_history'"
        ).fetchone()
        if table_exists and not deal_type:
            where = []
            parameters = []
            if start_date is not None:
                where.append("sale_date >= ?")
                parameters.append(start_date.isoformat())
            if end_date is not None:
                where.append("sale_date <= ?")
                parameters.append(end_date.isoformat())
            if model:
                where.append("model = ?")
                parameters.append(model)
            query = "SELECT id, store, stock_no, sale_date, model, sale_price, trade_allowance, front_gross, backend_gross, counts_toward_units, source_file FROM deal_history"
            if where:
                query += " WHERE " + " AND ".join(where)
            result = connection.exec_driver_sql(query, tuple(parameters))
            for row in result:
                (
                    history_id,
                    store,
                    stock_no,
                    sale_date_text,
                    model_value,
                    sale_price,
                    trade_allowance,
                    front_gross,
                    backend_gross,
                    counts_toward_units,
                    source_file,
                ) = row
                imported_rows.append(
                    {
                        "Date": pd.to_datetime(sale_date_text).date() if sale_date_text else None,
                        "Stock Number": stock_no,
                        "Year": None,
                        "Model": model_value,
                        "Deal Type": "Imported",
                        "Source": "Imported packet",
                        "Store": "Other store (non-counting)" if store == "other_store" else "Imperial Chevrolet",
                        "Units": float(counts_toward_units or 0),
                        "Front Gross": None if front_gross is None else float(front_gross),
                        "Back Gross": None if backend_gross is None else float(backend_gross),
                        "Total Gross": None,
                        "Deal Pay": None,
                        "_deal_id": None,
                    }
                )

    rows = [*legacy_rows, *imported_rows]
    rows.sort(
        key=lambda row: (
            row["Date"] is not None,
            row["Date"] or date.min,
        ),
        reverse=True,
    )
    return pd.DataFrame(
        rows,
        columns=[
            "Date",
            "Stock Number",
            "Year",
            "Model",
            "Deal Type",
            "Source",
            "Store",
            "Units",
            "Front Gross",
            "Back Gross",
            "Total Gross",
            "Deal Pay",
            "_deal_id",
        ],
    )


def summarize_sales_log(
    deals: pd.DataFrame, *, engine: Optional[Engine] = None
) -> dict[str, Optional[float]]:
    """Summarize filtered deals, including recorded CSI and volume pay."""
    if deals.empty:
        return {
            "units": 0.0,
            "front_gross": 0.0,
            "back_gross": 0.0,
            "total_gross": 0.0,
            "total_pay": 0.0,
        }

    def sum_if_complete(column: str) -> Optional[float]:
        values = deals[column]
        if values.isna().any():
            return None
        return float(values.sum())

    gross_summary = {
        "front_gross": sum_if_complete("Front Gross"),
        "back_gross": sum_if_complete("Back Gross"),
        "total_gross": sum_if_complete("Total Gross"),
    }
    has_unknown_pay = (
        deals["_deal_id"].isna().any()
        or deals["Front Gross"].isna().any()
        or deals["Back Gross"].isna().any()
        or deals["Total Gross"].isna().any()
    )

    config = load_config()
    with Session(engine or get_engine()) as session:
        deal_ids = [deal_id for deal_id in deals["_deal_id"].tolist() if deal_id is not None]
        if not deal_ids:
            return {
                "units": float(deals["Units"].sum()),
                **gross_summary,
                "total_pay": None,
            }
        components = (
            session.query(PayComponent)
            .filter(PayComponent.deal_id.in_(deal_ids))
            .all()
        )
    components_by_deal: dict[int, list[PayComponent]] = {}
    for component in components:
        if component.deal_id is not None:
            components_by_deal.setdefault(component.deal_id, []).append(component)

    pay_by_month: dict[str, dict[str, list[Decimal]]] = {}
    for deal_id in deal_ids:
        matching_rows = deals.index[deals["_deal_id"] == deal_id]
        if len(matching_rows) == 0:
            continue
        deal = deals.loc[matching_rows[0]]
        deal_date = deal["Date"]
        if pd.isna(deal_date):
            continue
        period = deal_date.strftime("%Y-%m")
        summary = pay_by_month.setdefault(
            period, {"deal_pay": [], "units": [], "csi_bonus": []}
        )
        for component in components_by_deal.get(deal_id, []):
            amount = component.amount or Decimal("0")
            if component.component_name == "units":
                summary["units"].append(amount)
            elif component.component_name == "csi_bonus":
                summary["csi_bonus"].append(amount)
            elif component.component_name != "volume_bonus":
                summary["deal_pay"].append(amount)

    total_pay = Decimal("0")
    tiers = config["pay_plan"]["volume_bonus_tiers"]
    for month in pay_by_month.values():
        csi_bonus = sum(month["csi_bonus"], Decimal("0"))
        monthly = calculate_monthly_pay(
            month["deal_pay"],
            month["units"],
            tiers,
            csi_gate_met=csi_bonus > 0,
            csi_bonus=csi_bonus,
        )
        total_pay += monthly["pay_total"]

    return {
        "units": float(deals["Units"].sum()),
        **gross_summary,
        "total_pay": None if has_unknown_pay else float(total_pay),
    }
