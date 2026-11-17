from decimal import Decimal

from core.config import load_config
from core.gross import calculate_gross
from core.pay import calculate_deal_pay, calculate_monthly_pay


def main() -> None:
    pay_plan = load_config()["pay_plan"]
    deal = {
        "sale_price": Decimal("45000"),
        "cost": Decimal("42000"),
        "pack": Decimal("500"),
        "back_gross": Decimal("1500"),
        "trade_allowance": Decimal("10000"),
        "trade_acv": Decimal("8000"),
        "desk_commissionable_front": Decimal("800"),
    }
    gross = calculate_gross(
        deal["sale_price"],
        deal["cost"],
        deal["pack"],
        deal["trade_allowance"],
        deal["trade_acv"],
        deal["back_gross"],
        pay_plan["holdback_pct_of_invoice"],
    )
    pay = calculate_deal_pay(
        deal["back_gross"],
        pay_plan,
        desk_commissionable_front=deal["desk_commissionable_front"],
        estimated_front_gross=gross["estimated_front_gross"],
        onstar_activated=True,
    )
    assert gross["estimated_front_gross"] == Decimal("500")
    assert pay["front_used"] == deal["desk_commissionable_front"]
    assert pay["front_commission_candidate"] == Decimal("40.00")
    assert pay["front_source"] == "desk_commissionable_front"
    monthly_pay = calculate_monthly_pay(
        [pay["pay_total"]],
        [1.0],
        pay_plan["volume_bonus_tiers"],
        csi_bonus=pay_plan["csi_bonus"],
    )

    print("Mock deal audit")
    print("Desk commissionable front: $800.00 (overrides the $500 formula estimate).")
    for line in gross["audit_trail"]:
        print(f"- {line}")
    for line in pay["audit_trail"]:
        print(f"- {line}")
    for line in monthly_pay["audit_trail"]:
        print(f"- {line}")
    print(f"Estimated front gross: ${gross['estimated_front_gross']:,.2f}")
    print(f"Total gross: ${gross['total_gross']:,.2f}")
    print(f"Projected pay: ${monthly_pay['pay_total']:,.2f}")


if __name__ == "__main__":
    main()