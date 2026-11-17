"""Deterministic gross calculations with explicit audit trails."""

from decimal import Decimal
from typing import Iterable, Union


MoneyInput = Union[Decimal, int, float, str]


def calculate_trade_net_equity(trade_allowance: MoneyInput, trade_acv: MoneyInput) -> dict:
    allowance = Decimal(str(trade_allowance))
    acv = Decimal(str(trade_acv))
    trade_net_equity = allowance - acv
    if trade_net_equity > 0:
        position_label = "Over-Allowance"
    elif trade_net_equity < 0:
        position_label = "Equity"
    else:
        position_label = "Even"
    return {
        "trade_net_equity": trade_net_equity,
        "trade_position_label": position_label,
        "audit_trail": [
            f"Trade net equity = allowance ({allowance}) - ACV ({acv}) = {trade_net_equity}.",
            f"Trade position = {position_label}; positive over-allowance reduces estimated front gross.",
        ],
    }


def calculate_estimated_front_gross(
    sale_price: MoneyInput,
    cost: MoneyInput,
    pack: MoneyInput,
    trade_allowance: MoneyInput,
    trade_acv: MoneyInput,
) -> dict:
    sale = Decimal(str(sale_price))
    vehicle_cost = Decimal(str(cost))
    pack_amount = Decimal(str(pack))
    trade_result = calculate_trade_net_equity(trade_allowance, trade_acv)
    trade_net_equity = trade_result["trade_net_equity"]
    front_gross = sale - vehicle_cost - pack_amount - trade_net_equity
    return {
        "estimated_front_gross": front_gross,
        "trade_net_equity": trade_net_equity,
        "trade_position_label": trade_result["trade_position_label"],
        "audit_trail": [
            *trade_result["audit_trail"],
            "Estimated front gross = sale price - cost - pack - trade net equity "
            f"= {sale} - {vehicle_cost} - {pack_amount} - {trade_net_equity} = {front_gross}.",
        ],
    }


def compare_desk_front_to_estimate(
    estimated_front_gross: MoneyInput,
    desk_commissionable_front: MoneyInput = None,
) -> dict:
    estimate = Decimal(str(estimated_front_gross))
    if desk_commissionable_front is None:
        return {
            "desk_commissionable_front": None,
            "difference": None,
            "matches": None,
            "audit_trail": [
                f"Desk commissionable front was not entered; formula front {estimate} remains an estimate."
            ],
        }

    desk_front = Decimal(str(desk_commissionable_front))
    difference = desk_front - estimate
    return {
        "desk_commissionable_front": desk_front,
        "difference": difference,
        "matches": difference == 0,
        "audit_trail": [
            f"Desk front comparison = desk ({desk_front}) - formula estimate ({estimate}) "
            f"= {difference}.",
        ],
    }


def calculate_holdback(cost: MoneyInput, holdback_pct_of_invoice: MoneyInput) -> dict:
    vehicle_cost = Decimal(str(cost))
    percentage = Decimal(str(holdback_pct_of_invoice))
    holdback = vehicle_cost * percentage
    return {
        "holdback": holdback,
        "audit_trail": [
            f"Holdback = cost ({vehicle_cost}) * holdback rate ({percentage}) = {holdback}."
        ],
    }


def calculate_total_gross(
    estimated_front_gross: MoneyInput,
    back_gross: MoneyInput,
    holdback: MoneyInput,
) -> dict:
    front = Decimal(str(estimated_front_gross))
    back = Decimal(str(back_gross))
    holdback_amount = Decimal(str(holdback))
    total_gross = front + back + holdback_amount
    return {
        "total_gross": total_gross,
        "audit_trail": [
            f"Total gross = estimated front gross ({front}) + back gross ({back}) "
            f"+ holdback ({holdback_amount}) = {total_gross}."
        ],
    }


def calculate_monthly_gross(gross_values: Iterable[MoneyInput]) -> dict:
    gross_amounts = [Decimal(str(value)) for value in gross_values]
    monthly_gross = sum(gross_amounts, Decimal("0"))
    return {
        "monthly_gross": monthly_gross,
        "audit_trail": [
            "Monthly gross = sum of deal total gross values "
            f"({', '.join(str(value) for value in gross_amounts)}) = {monthly_gross}."
        ],
    }


def calculate_gross(
    sale_price: MoneyInput,
    cost: MoneyInput,
    pack: MoneyInput,
    trade_allowance: MoneyInput,
    trade_acv: MoneyInput,
    back_gross: MoneyInput,
    holdback_pct_of_invoice: MoneyInput,
) -> dict:
    front_result = calculate_estimated_front_gross(
        sale_price, cost, pack, trade_allowance, trade_acv
    )
    holdback_result = calculate_holdback(cost, holdback_pct_of_invoice)
    total_result = calculate_total_gross(
        front_result["estimated_front_gross"], back_gross, holdback_result["holdback"]
    )
    return {
        "trade_net_equity": front_result["trade_net_equity"],
        "trade_position_label": front_result["trade_position_label"],
        "estimated_front_gross": front_result["estimated_front_gross"],
        "holdback": holdback_result["holdback"],
        "total_gross": total_result["total_gross"],
        "audit_trail": [
            *front_result["audit_trail"],
            *holdback_result["audit_trail"],
            *total_result["audit_trail"],
        ],
    }