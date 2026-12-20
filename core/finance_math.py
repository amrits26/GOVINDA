"""Deterministic customer finance calculations."""

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from typing import Any


_CENT = Decimal("0.01")
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")


def _decimal(value: Any, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} must be a valid number") from None
    if not number.is_finite():
        raise ValueError(f"{field} must be finite")
    return number


def _nonnegative(value: Any, field: str) -> Decimal:
    number = _decimal(value, field)
    if number < 0:
        raise ValueError(f"{field} cannot be negative")
    return number


def _positive_integer(value: Any, field: str) -> int:
    number = _decimal(value, field)
    if number <= 0 or number != number.to_integral_value():
        raise ValueError(f"{field} must be a positive whole number")
    return int(number)


def _money(value: Decimal) -> float:
    return float(value.quantize(_CENT, rounding=ROUND_HALF_UP))


def calculate_loan_payment(
    principal: Any,
    annual_apr: Any,
    term_months: Any,
) -> dict[str, Any]:
    """Calculate a fixed-payment loan and summarize its cost."""
    amount = _nonnegative(principal, "principal")
    apr = _nonnegative(annual_apr, "annual_apr")
    term = _positive_integer(term_months, "term_months")
    if apr > _HUNDRED:
        raise ValueError("annual_apr must be between 0 and 100 percent")

    monthly_rate = apr / Decimal("1200")
    if amount == 0:
        payment = _ZERO
    elif monthly_rate == 0:
        payment = amount / Decimal(term)
    else:
        factor = (Decimal("1") + monthly_rate) ** term
        payment = amount * monthly_rate * factor / (factor - Decimal("1"))
    total_paid = payment * term
    total_interest = total_paid - amount

    return {
        "principal": _money(amount),
        "annual_apr_percent": float(apr),
        "term_months": term,
        "monthly_payment": _money(payment),
        "total_paid": _money(total_paid),
        "total_interest": _money(total_interest),
        "audit_trail": [
            f"Monthly rate = {apr}% / 12 / 100 = {monthly_rate}.",
            (
                "Payment = principal / term because APR is zero."
                if monthly_rate == 0
                else "Payment = P*r*(1+r)^n / ((1+r)^n - 1)."
            ),
            f"Total interest = unrounded monthly payment x {term} - principal.",
        ],
    }


def calculate_lease_payment(
    msrp: Any,
    residual_percent: Any,
    money_factor: Any,
    term_months: Any,
    down_payment: Any = 0,
) -> dict[str, Any]:
    """Calculate standard lease depreciation and rent-charge components."""
    vehicle_price = _nonnegative(msrp, "msrp")
    residual_pct = _nonnegative(residual_percent, "residual_percent")
    factor = _nonnegative(money_factor, "money_factor")
    down = _nonnegative(down_payment, "down_payment")
    term = _positive_integer(term_months, "term_months")
    if residual_pct > _HUNDRED:
        raise ValueError("residual_percent must be between 0 and 100")
    if down > vehicle_price:
        raise ValueError("down_payment cannot exceed msrp")

    residual_value = vehicle_price * residual_pct / _HUNDRED
    cap_cost = vehicle_price - down
    if residual_value > cap_cost:
        raise ValueError("residual value cannot exceed cap cost after down payment")
    depreciation = (cap_cost - residual_value) / Decimal(term)
    rent_charge = (cap_cost + residual_value) * factor
    monthly = depreciation + rent_charge
    total_paid = monthly * term + down

    return {
        "msrp": _money(vehicle_price),
        "down_payment": _money(down),
        "cap_cost": _money(cap_cost),
        "residual_percent": float(residual_pct),
        "residual_value": _money(residual_value),
        "money_factor": str(factor),
        "depreciation_charge": _money(depreciation),
        "rent_charge": _money(rent_charge),
        "monthly_payment": _money(monthly),
        "term_months": term,
        "total_paid": _money(total_paid),
        "audit_trail": [
            f"Residual value = MSRP x {residual_pct}% = {_money(residual_value)}.",
            f"Cap cost = MSRP - down payment = {_money(cap_cost)}.",
            "Monthly depreciation = (cap cost - residual value) / term.",
            "Monthly rent charge = (cap cost + residual value) x money factor.",
        ],
    }


def calculate_trade_equity(market_value: Any, amount_owed: Any) -> dict[str, Any]:
    """Calculate trade-in equity from market value and lender payoff."""
    value = _nonnegative(market_value, "market_value")
    if amount_owed is None:
        raise ValueError("amount_owed is required; provide the lender payoff")
    payoff = _nonnegative(amount_owed, "amount_owed")
    equity = value - payoff
    status = "positive" if equity > 0 else "negative" if equity < 0 else "neutral"

    return {
        "market_value": _money(value),
        "amount_owed": _money(payoff),
        "equity": _money(equity),
        "status": status,
        "audit_trail": [
            f"Trade equity = market value {value} - lender payoff {payoff}."
        ],
    }


def calculate_break_even(
    electric_vehicle_price: Any,
    gas_vehicle_price: Any,
    electric_vehicle_mpge: Any,
    gas_vehicle_mpg: Any,
    gasoline_cost_per_gallon: Any,
    electricity_cost_per_kwh: Any,
    annual_mileage: Any = 12000,
) -> dict[str, Any]:
    """Estimate miles until EV fuel savings recover its purchase-price premium."""
    ev_price = _nonnegative(electric_vehicle_price, "electric_vehicle_price")
    gas_price = _nonnegative(gas_vehicle_price, "gas_vehicle_price")
    ev_efficiency = _decimal(electric_vehicle_mpge, "electric_vehicle_mpge")
    gas_efficiency = _decimal(gas_vehicle_mpg, "gas_vehicle_mpg")
    gas_cost = _nonnegative(gasoline_cost_per_gallon, "gasoline_cost_per_gallon")
    electric_cost = _nonnegative(electricity_cost_per_kwh, "electricity_cost_per_kwh")
    yearly_miles = _positive_integer(annual_mileage, "annual_mileage")
    if ev_efficiency <= 0:
        raise ValueError("electric_vehicle_mpge must be greater than zero")
    if gas_efficiency <= 0:
        raise ValueError("gas_vehicle_mpg must be greater than zero")

    gas_per_mile = gas_cost / gas_efficiency
    ev_per_mile = electric_cost * Decimal("33.7") / ev_efficiency
    savings_per_mile = gas_per_mile - ev_per_mile
    price_premium = ev_price - gas_price

    if price_premium <= 0:
        status = "at_purchase"
        break_even_miles = 0
        break_even_years = _ZERO
    elif savings_per_mile <= 0:
        status = "not_reached"
        break_even_miles = None
        break_even_years = None
    else:
        status = "reached"
        break_even_miles = int(
            (price_premium / savings_per_mile).to_integral_value(
                rounding=ROUND_CEILING
            )
        )
        break_even_years = Decimal(break_even_miles) / Decimal(yearly_miles)

    return {
        "status": status,
        "price_premium": _money(price_premium),
        "gas_cost_per_mile": _money(gas_per_mile),
        "electric_cost_per_mile": _money(ev_per_mile),
        "fuel_savings_per_mile": _money(savings_per_mile),
        "break_even_miles": break_even_miles,
        "break_even_years": (
            _money(break_even_years) if break_even_years is not None else None
        ),
        "annual_mileage": yearly_miles,
        "audit_trail": [
            f"Gas cost per mile = {gas_cost} / {gas_efficiency}.",
            f"EV cost per mile = {electric_cost} x 33.7 / {ev_efficiency}.",
            f"Purchase-price premium = EV price {ev_price} - gas price {gas_price}.",
            (
                "No finite break-even point: EV operating savings are not positive."
                if status == "not_reached"
                else "Break-even miles = ceiling(price premium / fuel savings per mile)."
            ),
        ],
    }
