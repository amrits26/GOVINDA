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
    """Return saved deals with recorded units and deal pay, filtered locally."""
    engine = engine or get_engine()
    create_db(engine)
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

    rows = []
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
        rows.append(
            {
                "Date": deal["deal_date"],
                "Stock Number": deal["stock_number"],
                "Year": deal["year"],
                "Model": deal["model"],
                "Deal Type": deal["deal_type"],
                "Units": float(units),
                "Front Gross": float(deal["front_gross"] or 0),
                "Back Gross": float(deal["back_gross"] or 0),
                "Total Gross": float(deal["total_gross"] or 0),
                "Deal Pay": float(deal_pay),
                "_deal_id": deal_id,
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "Date",
            "Stock Number",
            "Year",
            "Model",
            "Deal Type",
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
) -> dict[str, float]:
    """Summarize filtered deals, including recorded CSI and volume pay."""
    if deals.empty:
        return {
            "units": 0.0,
            "front_gross": 0.0,
            "back_gross": 0.0,
            "total_gross": 0.0,
            "total_pay": 0.0,
        }

    config = load_config()
    with Session(engine or get_engine()) as session:
        deal_ids = deals["_deal_id"].tolist()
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
        deal = deals.loc[deals["_deal_id"] == deal_id].iloc[0]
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
        "front_gross": float(deals["Front Gross"].sum()),
        "back_gross": float(deals["Back Gross"].sum()),
        "total_gross": float(deals["Total Gross"].sum()),
        "total_pay": float(total_pay),
    }
