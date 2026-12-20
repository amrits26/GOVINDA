from decimal import Decimal

import pytest

from core.finance_math import (
    calculate_break_even,
    calculate_lease_payment,
    calculate_loan_payment,
    calculate_trade_equity,
)
from core.tools import TOOL_FUNCTIONS, TOOL_SCHEMAS


def test_loan_payment_includes_zero_rate_and_interest_breakdowns():
    zero_rate = calculate_loan_payment("12000", "0", 12)
    standard = calculate_loan_payment(20000, Decimal("6"), 60)

    assert zero_rate["monthly_payment"] == 1000.0
    assert zero_rate["total_interest"] == 0.0
    assert standard["monthly_payment"] == 386.66
    assert standard["total_interest"] > 0
    assert len(standard["audit_trail"]) >= 3


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"principal": -1, "annual_apr": 5, "term_months": 60}, "principal"),
        ({"principal": 1, "annual_apr": 101, "term_months": 60}, "annual_apr"),
        ({"principal": 1, "annual_apr": 5, "term_months": 0}, "term_months"),
        ({"principal": "NaN", "annual_apr": 5, "term_months": 60}, "finite"),
    ],
)
def test_loan_payment_rejects_invalid_inputs(kwargs, message):
    with pytest.raises(ValueError, match=message):
        calculate_loan_payment(**kwargs)


def test_lease_payment_breaks_down_depreciation_and_rent_charge():
    result = calculate_lease_payment(30000, 60, "0.002", 36, 2000)

    assert result["cap_cost"] == 28000.0
    assert result["residual_value"] == 18000.0
    assert result["depreciation_charge"] == pytest.approx(277.78)
    assert result["rent_charge"] == 92.0
    assert result["monthly_payment"] == pytest.approx(369.78)
    assert result["total_paid"] > result["down_payment"]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"msrp": -1, "residual_percent": 60, "money_factor": 0.002, "term_months": 36}, "msrp"),
        ({"msrp": 30000, "residual_percent": 101, "money_factor": 0.002, "term_months": 36}, "residual_percent"),
        ({"msrp": 30000, "residual_percent": 60, "money_factor": -0.1, "term_months": 36}, "money_factor"),
        ({"msrp": 30000, "residual_percent": 60, "money_factor": 0.002, "term_months": 0}, "term_months"),
    ],
)
def test_lease_payment_rejects_invalid_inputs(kwargs, message):
    with pytest.raises(ValueError, match=message):
        calculate_lease_payment(**kwargs)


def test_trade_equity_handles_positive_negative_and_required_payoff():
    assert calculate_trade_equity(12000, 10000)["equity"] == 2000.0
    underwater = calculate_trade_equity(20000, 25000)
    assert underwater["equity"] == -5000.0
    assert underwater["status"] == "negative"
    with pytest.raises(ValueError, match="required"):
        calculate_trade_equity(12000, None)


def test_break_even_returns_mileage_or_not_reached_status():
    result = calculate_break_even(
        electric_vehicle_price=40000,
        gas_vehicle_price=30000,
        electric_vehicle_mpge=100,
        gas_vehicle_mpg=30,
        gasoline_cost_per_gallon=4,
        electricity_cost_per_kwh=0.15,
        annual_mileage=12000,
    )
    assert result["status"] == "reached"
    assert result["break_even_miles"] == 120798
    assert result["break_even_years"] == pytest.approx(10.07)

    never = calculate_break_even(31000, 30000, 100, 30, 2, 0.5)
    assert never["status"] == "not_reached"
    assert never["break_even_miles"] is None


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"electric_vehicle_price": -1, "gas_vehicle_price": 1, "electric_vehicle_mpge": 100, "gas_vehicle_mpg": 30, "gasoline_cost_per_gallon": 4, "electricity_cost_per_kwh": 0.15}, "electric_vehicle_price"),
        ({"electric_vehicle_price": 1, "gas_vehicle_price": 1, "electric_vehicle_mpge": 0, "gas_vehicle_mpg": 30, "gasoline_cost_per_gallon": 4, "electricity_cost_per_kwh": 0.15}, "electric_vehicle_mpge"),
        ({"electric_vehicle_price": 1, "gas_vehicle_price": 1, "electric_vehicle_mpge": 100, "gas_vehicle_mpg": 30, "gasoline_cost_per_gallon": 4, "electricity_cost_per_kwh": 0.15, "annual_mileage": 0}, "annual_mileage"),
    ],
)
def test_break_even_rejects_invalid_inputs(kwargs, message):
    with pytest.raises(ValueError, match=message):
        calculate_break_even(**kwargs)


def test_finance_tools_are_registered_with_closed_schemas():
    names = {schema["function"]["name"] for schema in TOOL_SCHEMAS}
    for name in (
        "calculate_loan_payment",
        "calculate_lease_payment",
        "calculate_trade_equity",
        "calculate_break_even",
    ):
        schema = next(item["function"] for item in TOOL_SCHEMAS if item["function"]["name"] == name)
        assert name in names
        assert schema["parameters"]["additionalProperties"] is False
        assert TOOL_FUNCTIONS[name] is not None
