from decimal import Decimal

from core.pay import (
    calculate_deal_pay,
    calculate_monthly_pay,
    calculate_projected_deal_pay,
    calculate_volume_bonus,
)


PAY_PLAN = {
    "flat_per_unit": 200,
    "front_end_commission_pct": 0.05,
    "mini_deal_flat": 100,
    "mini_threshold": 500,
    "flat_stacks_on_mini": False,
    "volume_bonus_tiers": [
        {"units": 10, "bonus": 500},
        {"units": 15, "bonus": 1000},
        {"units": 20, "bonus": 2000},
    ],
    "back_end_spiff_pct": 0.03,
    "csi_bonus": 300,
    "onstar_activation_bonus": 25,
    "onstar_retention_bonus": 50,
}


def assert_audited(result):
    assert isinstance(result, dict)
    assert isinstance(result["audit_trail"], list)
    assert result["audit_trail"]
    assert all(isinstance(item, str) for item in result["audit_trail"])


def test_desk_front_overrides_formula_estimate_for_pay():
    result = calculate_deal_pay(
        1_500,
        PAY_PLAN,
        desk_commissionable_front=800,
        estimated_front_gross=500,
        onstar_activated=True,
    )

    assert result["front_source"] == "desk_commissionable_front"
    assert result["front_used"] == Decimal("800")
    assert result["front_commission_candidate"] == Decimal("40.00")
    assert result["base_components"]["flat_per_unit"] == Decimal("200")
    assert result["components"]["back_spiff"] == Decimal("45.00")
    assert result["bonuses"]["onstar_activation_bonus"] == Decimal("25")
    assert "csi_bonus" not in result["components"]
    assert result["pay_total"] == Decimal("270.00")
    assert_audited(result)


def test_mini_replaces_front_percentage_below_threshold():
    result = calculate_deal_pay(
        0,
        PAY_PLAN,
        desk_commissionable_front=499.99,
    )

    assert result["components"]["mini"] == Decimal("100")
    assert "flat_per_unit" not in result["components"]
    assert result["pay_total"] == Decimal("100")
    assert_audited(result)


def test_front_percentage_and_flat_use_the_higher_amount():
    plan = {**PAY_PLAN, "front_end_commission_pct": 0.5}
    result = calculate_deal_pay(0, plan, desk_commissionable_front=800)

    assert result["base_components"]["front_commission"] == Decimal("400.0")
    assert result["base_pay"] == Decimal("400.0")
    assert_audited(result)


def test_flat_can_stack_on_mini_only_when_enabled():
    plan = {**PAY_PLAN, "flat_stacks_on_mini": True}
    result = calculate_deal_pay(0, plan, desk_commissionable_front=400)

    assert result["base_components"]["mini_plus_flat"] == Decimal("300")
    assert result["base_pay"] == Decimal("300")
    assert_audited(result)


def test_half_units_and_unwinds_determine_highest_volume_tier():
    result = calculate_volume_bonus(
        [1.0] * 9 + [0.5, 0.5, -1.0],
        PAY_PLAN["volume_bonus_tiers"],
    )

    assert result["units_total"] == Decimal("9.0")
    assert result["volume_bonus"] == Decimal("0")
    assert result["tier_units"] is None
    assert_audited(result)

    threshold_result = calculate_volume_bonus(
        [1.0] * 9 + [0.5] * 2,
        PAY_PLAN["volume_bonus_tiers"],
    )
    assert threshold_result["units_total"] == Decimal("10.0")
    assert threshold_result["volume_bonus"] == Decimal("500")
    assert_audited(threshold_result)


def test_monthly_pay_adds_highest_volume_bonus_once():
    result = calculate_monthly_pay(
        [595, 250],
        [1.0] * 10,
        PAY_PLAN["volume_bonus_tiers"],
    )

    assert result["deal_pay_total"] == Decimal("845")
    assert result["volume_bonus"] == Decimal("500")
    assert result["pay_total"] == Decimal("1345")
    assert_audited(result)


def test_csi_bonus_is_only_added_by_monthly_gate():
    not_met = calculate_monthly_pay(
        [100], [], PAY_PLAN["volume_bonus_tiers"], csi_bonus=PAY_PLAN["csi_bonus"]
    )
    met = calculate_monthly_pay(
        [100], [], PAY_PLAN["volume_bonus_tiers"],
        csi_gate_met=True,
        csi_bonus=PAY_PLAN["csi_bonus"],
    )

    assert not_met["csi_bonus"] == Decimal("0")
    assert not_met["pay_total"] == Decimal("100")
    assert met["csi_bonus"] == Decimal("300")
    assert met["pay_total"] == Decimal("400")
    assert_audited(not_met)
    assert_audited(met)


def test_projected_deal_pay_allocates_only_incremental_monthly_bonus():
    result = calculate_projected_deal_pay(595, 0, 500)

    assert result["projected_deal_pay"] == Decimal("1095")
    assert_audited(result)