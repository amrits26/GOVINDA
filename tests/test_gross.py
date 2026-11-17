from decimal import Decimal

from core.gross import (
    calculate_estimated_front_gross,
    calculate_gross,
    calculate_holdback,
    calculate_monthly_gross,
    calculate_total_gross,
    calculate_trade_net_equity,
    compare_desk_front_to_estimate,
)


def assert_audited(result):
    assert isinstance(result, dict)
    assert isinstance(result["audit_trail"], list)
    assert result["audit_trail"]
    assert all(isinstance(item, str) for item in result["audit_trail"])


def test_trade_net_equity_and_estimated_front_gross():
    trade = calculate_trade_net_equity(10_000, 8_000)
    front = calculate_estimated_front_gross(45_000, 42_000, 500, 10_000, 8_000)

    assert trade["trade_net_equity"] == Decimal("2000")
    assert trade["trade_position_label"] == "Over-Allowance"
    assert front["estimated_front_gross"] == Decimal("500")
    assert_audited(trade)
    assert_audited(front)


def test_holdback_total_and_monthly_gross():
    holdback = calculate_holdback(42_000, "0.03")
    total = calculate_total_gross(500, 1_500, holdback["holdback"])
    monthly = calculate_monthly_gross([total["total_gross"], 100])

    assert holdback["holdback"] == Decimal("1260.00")
    assert total["total_gross"] == Decimal("3260.00")
    assert monthly["monthly_gross"] == Decimal("3360.00")
    assert_audited(holdback)
    assert_audited(total)
    assert_audited(monthly)


def test_trade_net_equity_is_labeled_when_acv_exceeds_allowance():
    result = calculate_trade_net_equity(8_000, 10_000)

    assert result["trade_net_equity"] == Decimal("-2000")
    assert result["trade_position_label"] == "Equity"
    assert_audited(result)


def test_combined_gross_calculation_returns_all_results():
    result = calculate_gross(45_000, 42_000, 500, 10_000, 8_000, 1_500, "0.03")

    assert result["estimated_front_gross"] == Decimal("500")
    assert result["trade_net_equity"] == Decimal("2000")
    assert result["holdback"] == Decimal("1260.00")
    assert result["total_gross"] == Decimal("3260.00")
    assert_audited(result)


def test_desk_front_comparison_reports_override_difference():
    result = compare_desk_front_to_estimate(500, 800)

    assert result["difference"] == Decimal("300")
    assert result["matches"] is False
    assert_audited(result)