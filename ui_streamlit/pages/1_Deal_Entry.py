from datetime import date
from decimal import Decimal

import streamlit as st
from sqlalchemy.orm import Session

from core.config import load_config
from core.db import Deal, OnstarRecord, PayComponent, create_db, get_engine
from core.gross import (
    calculate_gross,
    calculate_holdback,
    compare_desk_front_to_estimate,
)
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


def collect_calculation_inputs(values: dict, pay_plan: dict, csi_gate_met: bool) -> dict:
    missing = [
        field_name
        for field_name in ("sale_price", "cost", "back_gross")
        if values[field_name] is None
    ]
    if values["has_trade"]:
        missing.extend(
            field_name
            for field_name in ("trade_allowance", "trade_acv")
            if values[field_name] is None
        )
    if missing:
        raise ValueError(f"Enter required values: {', '.join(missing)}")

    gross = calculate_gross(
        values["sale_price"],
        values["cost"],
        values["pack"],
        values["trade_allowance"],
        values["trade_acv"],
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
        "gross": gross,
        "front_comparison": front_comparison,
        "deal_pay": deal_pay,
        "projected_deal_pay": projected_deal_pay["projected_deal_pay"],
        "projected_deal_pay_audit": projected_deal_pay["audit_trail"],
        "projected_month_pay": projected_month_pay,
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
    sale_price = gross_row[0].number_input(
        "Sale price", min_value=0.0, value=None, step=100.0
    )
    cost = gross_row[1].number_input("Cost", min_value=0.0, value=None, step=100.0)
    pack = gross_row[2].number_input(
        "Pack (estimate)", min_value=0.0, value=float(pay_plan["pack_default"]), step=50.0
    )
    holdback_result = (
        None if cost is None else calculate_holdback(cost, pay_plan["holdback_pct_of_invoice"])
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
    trade_allowance_input = trade_row[0].number_input(
        "Trade allowance", min_value=0.0, value=None, step=100.0, disabled=not has_trade
    )
    trade_acv_input = trade_row[1].number_input(
        "Trade ACV", min_value=0.0, value=None, step=100.0, disabled=not has_trade
    )
    back_gross = trade_row[2].number_input("Back gross", value=None, step=100.0)

    st.subheader("Commission and deal status")
    commission_row = st.columns(4)
    commissionable_front = commission_row[0].number_input(
        "Desk Commissionable Front", value=None, step=100.0
    )
    deal_type = commission_row[1].selectbox(
        "Deal type", options=["", "New", "Used", "Lease", "Other"]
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
        "the estimate is used provisionally. "
        "Total gross = estimated front + back gross + holdback."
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
    "sale_price": sale_price,
    "cost": cost,
    "pack": pack,
    "holdback": holdback,
    "has_trade": has_trade,
    "trade_allowance": trade_allowance_input if has_trade else 0.0,
    "trade_acv": trade_acv_input if has_trade else 0.0,
    "desk_commissionable_front": commissionable_front,
    "back_gross": back_gross,
    "deal_type": deal_type or None,
    "notes": notes.strip() or None,
    "units": units,
    "onstar_activated": onstar_activated,
    "onstar_retained": onstar_retained,
}

if preview_clicked or save_clicked:
    try:
        results = collect_calculation_inputs(values, pay_plan, csi_gate_met)
    except (ValueError, KeyError) as error:
        st.error(str(error))
    else:
        gross = results["gross"]
        st.subheader("Live pencil")
        result_columns = st.columns(4)
        result_columns[0].metric(
            "Estimated front gross", format_money(gross["estimated_front_gross"])
        )
        result_columns[1].metric(
            "Commissionable front used", format_money(results["deal_pay"]["front_used"])
        )
        result_columns[2].metric("Total gross", format_money(gross["total_gross"]))
        result_columns[3].metric("Base pay", format_money(results["deal_pay"]["base_pay"]))
        bonus_columns = st.columns(4)
        bonus_columns[0].metric(
            "Deal bonuses", format_money(results["deal_pay"]["bonus_total"])
        )
        bonus_columns[1].metric(
            "Projected volume bonus",
            format_money(results["projected_month_pay"]["volume_bonus"]),
        )
        bonus_columns[2].metric(
            "Projected CSI bonus", format_money(results["projected_month_pay"]["csi_bonus"])
        )
        bonus_columns[3].metric(
            "Projected MTD pay", format_money(results["projected_month_pay"]["pay_total"])
        )

        if values["desk_commissionable_front"] is None:
            st.warning("Desk commissionable front is missing; projected pay uses the formula estimate.")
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
            st.info(
                f"Trade equity: {format_money(-gross['trade_net_equity'])}."
            )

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

        if save_clicked:
            if not reviewed:
                st.error("Review the deal and check the confirmation box before saving.")
            else:
                with Session(engine) as session:
                    try:
                        with session.begin():
                            deal = Deal(
                                deal_date=deal_date,
                                stock_number=values["stock_number"],
                                customer_id=values["customer_id"],
                                year=values["year"],
                                make=values["make"],
                                model=values["model"],
                                trim=values["trim"],
                                sale_price=Decimal(str(sale_price)),
                                cost=Decimal(str(cost)),
                                pack=Decimal(str(pack)),
                                holdback=gross["holdback"],
                                trade_allowance=Decimal(str(values["trade_allowance"])),
                                trade_acv=Decimal(str(values["trade_acv"])),
                                front_gross=results["deal_pay"]["front_used"],
                                back_gross=Decimal(str(back_gross)),
                                total_gross=gross["total_gross"],
                                deal_type=values["deal_type"],
                                notes=values["notes"],
                            )
                            session.add(deal)
                            session.flush()
                            period = deal_date.strftime("%Y-%m")
                            for component_name, amount in results["deal_pay"]["components"].items():
                                session.add(
                                    PayComponent(
                                        deal_id=deal.id,
                                        component_name=component_name,
                                        amount=amount,
                                        pay_period=period,
                                    )
                                )
                            session.add(
                                PayComponent(
                                    deal_id=deal.id,
                                    component_name="units",
                                    amount=Decimal(str(units)),
                                    pay_period=period,
                                )
                            )
                            if onstar_activated:
                                session.add(
                                    OnstarRecord(
                                        deal_id=deal.id,
                                        customer_id=values["customer_id"],
                                        activation_date=deal_date,
                                        commission_amount=Decimal(
                                            str(pay_plan["onstar_activation_bonus"])
                                        ),
                                    )
                                )
                    except Exception:
                        st.error("Database error: no deal was saved.")
                    else:
                        st.success("Deal saved.")
                        st.rerun()