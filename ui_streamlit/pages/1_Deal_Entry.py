from datetime import date
from decimal import Decimal, InvalidOperation

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from core.config import load_config
from core.db import Deal, PayComponent, create_db, get_engine
from core.deal_storage import save_deal_entry
from core.gross import calculate_holdback, compare_desk_front_to_estimate
from core.gross import calculate_gross
from core.pay import (
    calculate_deal_pay,
    calculate_monthly_pay,
    calculate_projected_deal_pay,
)


st.set_page_config(page_title="Deal Entry | GOVINDA", layout="wide")
st.title("Deal Entry")
st.caption(
    "Customer ID is a nickname you choose. Do not enter full names, SSNs, addresses, "
    "or credit-application data."
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


def format_money(value: Decimal) -> str:
    return f"${value:,.2f}"


def optional_decimal(value: str, field_name: str, *, nonnegative: bool = False):
    normalized = value.strip()
    if not normalized:
        return None, None
    try:
        parsed = Decimal(normalized)
    except InvalidOperation:
        return None, f"{field_name} must be a valid number."
    if not parsed.is_finite():
        return None, f"{field_name} must be a finite number."
    if nonnegative and parsed < 0:
        return None, f"{field_name} cannot be negative."
    return parsed, None


def collect_calculation_inputs(values: dict, pay_plan: dict, csi_gate_met: bool) -> dict:
    required_gross = ["sale_price", "cost", "back_gross", "pack"]
    missing = [field_name for field_name in required_gross if values[field_name] is None]
    if values["has_trade"]:
        missing.extend(
            field_name
            for field_name in ("trade_allowance", "trade_acv")
            if values[field_name] is None
        )
    if missing:
        return {"gross_verified": False, "missing_fields": missing}

    gross = calculate_gross(
        values["sale_price"],
        values["cost"],
        values["pack"],
        values["trade_allowance"] if values["has_trade"] else Decimal("0"),
        values["trade_acv"] if values["has_trade"] else Decimal("0"),
        values["back_gross"],
        pay_plan["holdback_pct_of_invoice"],
    )
    front_comparison = compare_desk_front_to_estimate(
        gross["estimated_front_gross"], values["desk_commissionable_front"]
    )
    deal_pay = calculate_deal_pay(
        values["back_gross"],
        pay_plan,
        desk_commissionable_front=values["desk_commissionable_front"],
        estimated_front_gross=gross["estimated_front_gross"],
        units=values["units"],
        onstar_activated=values["onstar_activated"],
        onstar_retained=values["onstar_retained"],
    )
    period = values["deal_date"].strftime("%Y-%m")
    month_start = values["deal_date"].replace(day=1)
    with Session(get_database_engine()) as session:
        existing_components = (
            session.query(PayComponent)
            .join(Deal, PayComponent.deal_id == Deal.id)
            .filter(
                PayComponent.pay_period == period,
                Deal.deal_date >= month_start,
                Deal.deal_date <= values["deal_date"],
            )
            .all()
        )
    existing_pay_values = [
        component.amount
        for component in existing_components
        if component.component_name not in {"units", "csi_bonus"}
        and component.amount is not None
    ]
    existing_units = [
        component.amount
        for component in existing_components
        if component.component_name == "units" and component.amount is not None
    ]
    previous_month_pay = calculate_monthly_pay(
        existing_pay_values,
        existing_units,
        pay_plan["volume_bonus_tiers"],
        csi_gate_met=csi_gate_met,
        csi_bonus=pay_plan["csi_bonus"],
    )
    projected_month_pay = calculate_monthly_pay(
        [*existing_pay_values, deal_pay["pay_total"]],
        [*existing_units, values["units"]],
        pay_plan["volume_bonus_tiers"],
        csi_gate_met=csi_gate_met,
        csi_bonus=pay_plan["csi_bonus"],
    )
    projected_deal_pay = calculate_projected_deal_pay(
        deal_pay["pay_total"],
        previous_month_pay["volume_bonus"],
        projected_month_pay["volume_bonus"],
    )

    return {
        "gross_verified": True,
        "gross": gross,
        "front_comparison": front_comparison,
        "deal_pay": deal_pay,
        "projected_month_pay": projected_month_pay,
        "projected_deal_pay": projected_deal_pay["projected_deal_pay"],
        "projected_deal_pay_audit": projected_deal_pay["audit_trail"],
    }


config = load_config()
pay_plan = config["pay_plan"]
engine = get_database_engine()
csi_gate_met = st.checkbox(
    "Monthly CSI gate met",
    help="Applies the CSI bonus only to the monthly projection; this selection is not saved.",
)

with st.form("deal_entry", clear_on_submit=False):
    st.subheader("Deal details")
    first_row = st.columns(3)
    deal_date = first_row[0].date_input("Deal date", value=date.today())
    stock_number = first_row[1].text_input("Stock number")
    customer_id = first_row[2].text_input("Customer nickname (optional)")

    vehicle_row = st.columns(4)
    vehicle_year = vehicle_row[0].number_input("Year (optional)", value=None, step=1, format="%d")
    make = vehicle_row[1].text_input("Make")
    model = vehicle_row[2].text_input("Model")
    trim = vehicle_row[3].text_input("Trim")

    st.subheader("Gross inputs")
    gross_row = st.columns(4)
    sale_price_text = gross_row[0].text_input("Sale price (optional)")
    cost_text = gross_row[1].text_input("Cost (optional)")
    pack_text = gross_row[2].text_input("Pack (optional)")
    parsed_cost, cost_error = optional_decimal(cost_text, "Cost", nonnegative=True)
    holdback_result = (
        None
        if parsed_cost is None or cost_error is not None
        else calculate_holdback(parsed_cost, pay_plan["holdback_pct_of_invoice"])
    )
    holdback_preview = (
        None if holdback_result is None else float(holdback_result["holdback"])
    )
    holdback = gross_row[3].number_input(
        "House Holdback (Not Commissionable)",
        value=holdback_preview,
        disabled=True,
        format="%.2f",
    )

    has_trade = st.checkbox("This deal includes a trade")
    trade_row = st.columns(3)
    trade_allowance_text = trade_row[0].text_input(
        "Trade allowance (optional)", disabled=not has_trade
    )
    trade_acv_text = trade_row[1].text_input("Trade ACV (optional)", disabled=not has_trade)
    back_gross_text = trade_row[2].text_input("Back gross (optional)")

    st.subheader("Commission and deal status")
    commission_row = st.columns(4)
    commissionable_front_text = commission_row[0].text_input(
        "Desk Commissionable Front (optional)"
    )
    deal_type = commission_row[1].selectbox(
        "Deal type", options=["New", "Used", "Lease", "Other"]
    )
    unit_choice = commission_row[2].selectbox(
        "Volume units",
        options=[("Full", 1.0), ("Half", 0.5), ("Unwind", -1.0)],
        format_func=lambda choice: f"{choice[0]} ({choice[1]:g})",
    )
    units = unit_choice[1]
    onstar_activated = commission_row[3].checkbox("OnStar activated")
    bonus_row = st.columns(2)
    onstar_retained = bonus_row[0].checkbox("OnStar retention bonus earned")
    notes = st.text_area(
        "Notes", help="Do not include SSNs, full addresses, or credit-application data."
    )

    st.caption(
        "Estimated front = sale price - cost - pack - (trade allowance - trade ACV). "
        "Desk commissionable front overrides the formula estimate for pay. If no desk value is entered, "
        "the estimate is used only when all calculation inputs are available. "
        "Missing values remain unverified and are saved as NULL."
    )
    reviewed = st.checkbox("I reviewed this deal and confirm it may be saved")
    button_row = st.columns(2)
    preview_clicked = button_row[0].form_submit_button("Preview calculations")
    save_clicked = button_row[1].form_submit_button("Save deal")

values = {
    "deal_date": deal_date,
    "stock_number": stock_number.strip() or None,
    "customer_id": customer_id.strip() or None,
    "year": int(vehicle_year) if vehicle_year is not None else None,
    "make": make.strip() or None,
    "model": model.strip() or None,
    "trim": trim.strip() or None,
    "sale_price": None,
    "cost": None,
    "pack": None,
    "holdback": holdback,
    "has_trade": has_trade,
    "trade_allowance": None,
    "trade_acv": None,
    "desk_commissionable_front": None,
    "back_gross": None,
    "deal_type": deal_type,
    "notes": notes.strip() or None,
    "units": units,
    "onstar_activated": onstar_activated,
    "onstar_retained": onstar_retained,
}

numeric_fields = (
    ("sale_price", sale_price_text, "Sale price", True),
    ("cost", cost_text, "Cost", True),
    ("pack", pack_text, "Pack", True),
    ("trade_allowance", trade_allowance_text, "Trade allowance", True),
    ("trade_acv", trade_acv_text, "Trade ACV", True),
    ("back_gross", back_gross_text, "Back gross", False),
    ("desk_commissionable_front", commissionable_front_text, "Desk commissionable front", False),
)
numeric_errors = []
for field_name, raw_value, label, nonnegative in numeric_fields:
    if field_name in {"trade_allowance", "trade_acv"} and not has_trade:
        continue
    parsed_value, error = optional_decimal(
        raw_value, label, nonnegative=nonnegative
    )
    values[field_name] = parsed_value
    if error:
        numeric_errors.append(error)

if preview_clicked or save_clicked:
    for error in numeric_errors:
        st.error(error)
    if numeric_errors:
        results = None
    else:
        results = collect_calculation_inputs(values, pay_plan, csi_gate_met)
    if results is not None and not results["gross_verified"]:
        missing_labels = ", ".join(results["missing_fields"])
        st.warning(f"UNVERIFIED — missing {missing_labels}. No gross or commission calculated.")
    elif results is not None:
        gross = results["gross"]
        st.subheader("Live pencil")
        result_columns = st.columns(3)
        result_columns[0].metric(
            "Estimated front gross", format_money(gross["estimated_front_gross"])
        )
        result_columns[1].metric("Total gross", format_money(gross["total_gross"]))
        result_columns[2].metric("Deal pay", format_money(results["deal_pay"]["pay_total"]))
        bonus_columns = st.columns(3)
        bonus_columns[0].metric(
            "Deal bonuses", format_money(results["deal_pay"]["bonus_total"])
        )
        bonus_columns[1].metric(
            "Projected volume bonus",
            format_money(results["projected_month_pay"]["volume_bonus"]),
        )
        bonus_columns[2].metric(
            "Projected MTD pay",
            format_money(results["projected_month_pay"]["pay_total"]),
        )

        if values["desk_commissionable_front"] is None:
            st.info("Desk commissionable front was not entered; estimated front is used.")
        elif not results["front_comparison"]["matches"]:
            st.warning(
                "Desk commissionable front "
                f"({format_money(results['front_comparison']['desk_commissionable_front'])}) "
                "differs from formula estimate "
                f"({format_money(gross['estimated_front_gross'])}). "
                "Pay uses the desk amount."
            )
        if gross["trade_position_label"] == "Over-Allowance":
            st.warning(
                f"Trade is over-allowance by {format_money(gross['trade_net_equity'])}; "
                "this reduces the formula front estimate."
            )
        elif gross["trade_position_label"] == "Equity":
            st.info(f"Trade equity: {format_money(-gross['trade_net_equity'])}.")

        with st.expander("Calculation audit trail"):
            for line in gross["audit_trail"]:
                st.write(f"- {line}")
            for line in results["front_comparison"]["audit_trail"]:
                st.write(f"- {line}")
            for line in results["deal_pay"]["audit_trail"]:
                st.write(f"- {line}")
            if holdback_result is not None:
                for line in holdback_result["audit_trail"]:
                    st.write(f"- {line}")
            for line in results["projected_deal_pay_audit"]:
                st.write(f"- {line}")
            for line in results["projected_month_pay"]["audit_trail"]:
                st.write(f"- {line}")

    if save_clicked and not numeric_errors:
        if not values["stock_number"]:
            st.error("Stock number is required.")
        elif not reviewed:
            st.error("Review this deal and confirm it may be saved.")
        else:
            try:
                _, gross_verified, missing_fields = save_deal_entry(
                    engine,
                    deal_date=deal_date,
                    stock_number=values["stock_number"],
                    deal_type=values["deal_type"],
                    year=values["year"],
                    make=values["make"],
                    model=values["model"],
                    trim=values["trim"],
                    customer_id=values["customer_id"],
                    sale_price=values["sale_price"],
                    cost=values["cost"],
                    pack=values["pack"],
                    trade_allowance=values["trade_allowance"],
                    trade_acv=values["trade_acv"],
                    has_trade=has_trade,
                    desk_commissionable_front=values["desk_commissionable_front"],
                    back_gross=values["back_gross"],
                    units=Decimal(str(units)),
                    onstar_activated=onstar_activated,
                    onstar_retained=onstar_retained,
                    notes=values["notes"],
                )
            except ValueError as error:
                st.error(str(error))
            except SQLAlchemyError:
                st.error("Database error: no deal was saved.")
            else:
                if gross_verified:
                    st.success("Deal saved with verified calculation inputs.")
                else:
                    st.success(
                        "Deal saved. Gross/pay remain unverified; missing values are stored as NULL."
                    )
                st.rerun()