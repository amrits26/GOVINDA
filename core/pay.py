"""Deterministic commission and volume-bonus calculations."""

from decimal import Decimal
from typing import Iterable, Mapping, Union


AmountInput = Union[Decimal, int, float, str]


def calculate_deal_pay(
    back_gross: AmountInput,
    pay_plan: Mapping[str, object],
    *,
    desk_commissionable_front: AmountInput = None,
    estimated_front_gross: AmountInput = None,
    units: AmountInput = 1,
    onstar_activated: bool = False,
    onstar_retained: bool = False,
) -> dict:
    if desk_commissionable_front is None and estimated_front_gross is None:
        raise ValueError("Provide desk_commissionable_front or estimated_front_gross")

    if desk_commissionable_front is not None:
        front = Decimal(str(desk_commissionable_front))
        front_source = "desk_commissionable_front"
    else:
        front = Decimal(str(estimated_front_gross))
        front_source = "estimated_front_gross"
    back = Decimal(str(back_gross))
    unit_count = Decimal(str(units))
    mini_threshold = Decimal(str(pay_plan["mini_threshold"]))
    mini_flat = Decimal(str(pay_plan["mini_deal_flat"]))
    front_rate = Decimal(str(pay_plan["front_end_commission_pct"]))
    flat_per_unit = Decimal(str(pay_plan["flat_per_unit"]))
    back_rate = Decimal(str(pay_plan["back_end_spiff_pct"]))
    flat_component = flat_per_unit * unit_count
    front_commission_candidate = front * front_rate

    if front < mini_threshold:
        if pay_plan["flat_stacks_on_mini"] is True:
            front_component = mini_flat + flat_component
            front_component_name = "mini_plus_flat"
            front_formula = (
                f"Mini plus configured flat = {mini_flat} + {flat_component} "
                f"because {front} < {mini_threshold} and flat_stacks_on_mini is True."
            )
        else:
            front_component = mini_flat
            front_component_name = "mini"
            front_formula = (
                f"Mini = {mini_flat} because {front} < {mini_threshold}; "
                "flat_stacks_on_mini is False."
            )
    else:
        if front_commission_candidate >= flat_component:
            front_component = front_commission_candidate
            front_component_name = "front_commission"
            chosen_front_formula = "front percentage"
        else:
            front_component = flat_component
            front_component_name = "flat_per_unit"
            chosen_front_formula = "flat per unit"
        front_formula = (
            f"Base front = max(front percentage {front_commission_candidate}, "
            f"flat per unit {flat_component}) = {front_component} ({chosen_front_formula})."
        )

    base_components = {
        front_component_name: front_component,
        "back_spiff": back * back_rate,
    }
    bonuses = {
        "onstar_activation_bonus": (
            Decimal(str(pay_plan["onstar_activation_bonus"]))
            if onstar_activated is True
            else Decimal("0")
        ),
        "onstar_retention_bonus": (
            Decimal(str(pay_plan["onstar_retention_bonus"]))
            if onstar_retained is True
            else Decimal("0")
        ),
    }
    base_pay = sum(base_components.values(), Decimal("0"))
    bonus_total = sum(bonuses.values(), Decimal("0"))
    components = {**base_components, **bonuses}
    pay_total = base_pay + bonus_total
    audit_trail = [
        f"Pay basis = {front_source} ({front}).",
        f"Front percentage candidate = {front} * {front_rate} = {front_commission_candidate}.",
        f"Flat candidate = {flat_per_unit} * units ({unit_count}) = {flat_component}.",
        front_formula,
        f"Back spiff = back gross ({back}) * rate ({back_rate}) = {base_components['back_spiff']}.",
        "CSI is excluded from deal pay and is evaluated only by calculate_monthly_pay.",
        "OnStar activation bonus = "
        f"{bonuses['onstar_activation_bonus']} (enabled only when explicitly True).",
        "OnStar retention bonus = "
        f"{bonuses['onstar_retention_bonus']} (enabled only when explicitly True).",
        f"Base pay = sum of base components = {base_pay}.",
        f"Deal bonuses = sum of deal bonuses = {bonus_total}.",
        f"Deal pay = base pay ({base_pay}) + deal bonuses ({bonus_total}) = {pay_total}.",
    ]
    return {
        "components": components,
        "base_components": base_components,
        "bonuses": bonuses,
        "front_used": front,
        "front_source": front_source,
        "front_commission_candidate": front_commission_candidate,
        "flat_candidate": flat_component,
        "base_pay": base_pay,
        "bonus_total": bonus_total,
        "pay_total": pay_total,
        "audit_trail": audit_trail,
    }


def calculate_volume_bonus(units: Iterable[AmountInput], volume_bonus_tiers: Iterable[Mapping[str, object]]) -> dict:
    unit_values = [Decimal(str(value)) for value in units]
    total_units = sum(unit_values, Decimal("0"))
    eligible_tiers = [
        (Decimal(str(tier["units"])), Decimal(str(tier["bonus"])))
        for tier in volume_bonus_tiers
        if Decimal(str(tier["units"])) <= total_units
    ]
    if eligible_tiers:
        tier_units, bonus = max(eligible_tiers, key=lambda tier: tier[0])
        tier_description = f"highest reached tier: {tier_units} units"
    else:
        tier_units = None
        bonus = Decimal("0")
        tier_description = "no volume tier reached"

    return {
        "units_total": total_units,
        "tier_units": tier_units,
        "volume_bonus": bonus,
        "audit_trail": [
            f"Monthly units = sum of {unit_values} = {total_units}.",
            f"Volume bonus = {bonus} ({tier_description}).",
        ],
    }


def calculate_monthly_pay(
    deal_pay_values: Iterable[AmountInput],
    units: Iterable[AmountInput],
    volume_bonus_tiers: Iterable[Mapping[str, object]],
    *,
    csi_gate_met: bool = False,
    csi_bonus: AmountInput = 0,
) -> dict:
    deal_pay_amounts = [Decimal(str(value)) for value in deal_pay_values]
    deal_pay_total = sum(deal_pay_amounts, Decimal("0"))
    bonus_result = calculate_volume_bonus(units, volume_bonus_tiers)
    csi_bonus_amount = Decimal(str(csi_bonus)) if csi_gate_met is True else Decimal("0")
    monthly_bonus_total = bonus_result["volume_bonus"] + csi_bonus_amount
    monthly_pay = deal_pay_total + monthly_bonus_total
    return {
        "deal_pay_total": deal_pay_total,
        "units_total": bonus_result["units_total"],
        "volume_bonus": bonus_result["volume_bonus"],
        "csi_bonus": csi_bonus_amount,
        "monthly_bonus_total": monthly_bonus_total,
        "pay_total": monthly_pay,
        "audit_trail": [
            f"Monthly deal pay = sum of deal pay values {deal_pay_amounts} = {deal_pay_total}.",
            *bonus_result["audit_trail"],
            f"Monthly CSI bonus = {csi_bonus_amount} (gate met: {csi_gate_met is True}).",
            f"Monthly pay = deal pay ({deal_pay_total}) + monthly bonuses "
            f"({monthly_bonus_total}) = {monthly_pay}.",
        ],
    }


def calculate_projected_deal_pay(
    deal_pay: AmountInput,
    previous_month_bonus: AmountInput,
    projected_month_bonus: AmountInput,
) -> dict:
    deal_amount = Decimal(str(deal_pay))
    previous_bonus = Decimal(str(previous_month_bonus))
    projected_bonus = Decimal(str(projected_month_bonus))
    bonus_change = projected_bonus - previous_bonus
    projected_deal_pay = deal_amount + bonus_change
    return {
        "projected_deal_pay": projected_deal_pay,
        "audit_trail": [
            "Projected deal pay = deal pay + (projected monthly volume bonus - "
            f"previous monthly volume bonus) = {deal_amount} + ({projected_bonus} "
            f"- {previous_bonus}) = {projected_deal_pay}.",
        ],
    }