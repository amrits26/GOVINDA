"""Weekly commission reconciliation against saved GOVINDA deals."""

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.config import load_config
from core.db import Deal, PayComponent, create_db, get_engine
from core.pay import calculate_deal_pay


def _validate_week(week_start: date, week_end: date) -> None:
    if week_start > week_end:
        raise ValueError("week_start must be on or before week_end")


def _stock_key(stock_number: str) -> str:
    return stock_number.strip().casefold()


def reconcile_week(
    week_start: date,
    week_end: date,
    actual_pay: float,
    *,
    engine: Optional[Engine] = None,
) -> dict:
    """Recalculate each deal's pay for a week and compare it with office pay."""
    _validate_week(week_start, week_end)
    actual = Decimal(str(actual_pay))
    if not actual.is_finite():
        raise ValueError("actual_pay must be a finite amount")

    engine = engine or get_engine()
    create_db(engine)
    pay_plan = load_config()["pay_plan"]

    with Session(engine) as session:
        deals = (
            session.query(Deal)
            .filter(Deal.deal_date >= week_start, Deal.deal_date <= week_end)
            .order_by(Deal.deal_date, Deal.id)
            .all()
        )
        deal_ids = [deal.id for deal in deals]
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

    reconciled_deals = []
    calculated_total = Decimal("0")
    for deal in deals:
        deal_components = components_by_deal.get(deal.id, [])
        units_values = [
            component.amount
            for component in deal_components
            if component.component_name == "units" and component.amount is not None
        ]
        unit_count = sum(units_values, Decimal("0")) if units_values else Decimal("1")
        pay = calculate_deal_pay(
            deal.back_gross or Decimal("0"),
            pay_plan,
            desk_commissionable_front=deal.front_gross or Decimal("0"),
            units=unit_count,
            onstar_activated=any(
                component.component_name == "onstar_activation_bonus"
                and component.amount is not None
                and component.amount > 0
                for component in deal_components
            ),
            onstar_retained=any(
                component.component_name == "onstar_retention_bonus"
                and component.amount is not None
                and component.amount > 0
                for component in deal_components
            ),
        )
        calculated_total += pay["pay_total"]
        reconciled_deals.append(
            {
                "id": deal.id,
                "date": deal.deal_date,
                "stock_number": deal.stock_number,
                "model": deal.model,
                "calculated_pay": pay["pay_total"],
                "pay_components": pay["components"],
                "audit_trail": [
                    (
                        f"Deal {deal.id} ({deal.stock_number or 'no stock number'}) "
                        f"on {deal.deal_date}: recalculated from saved commissionable front "
                        f"({deal.front_gross or Decimal('0')}), back gross "
                        f"({deal.back_gross or Decimal('0')}), and {unit_count} unit(s)."
                    ),
                    *pay["audit_trail"],
                ],
            }
        )

    return {
        "calculated": calculated_total,
        "actual": actual,
        "variance": actual - calculated_total,
        "deal_count": len(reconciled_deals),
        "deals": reconciled_deals,
    }


def get_missing_deals(
    week_start: date,
    week_end: date,
    office_stock_numbers: list[str],
    *,
    engine: Optional[Engine] = None,
) -> list[dict]:
    """List stock numbers missing from either the office sheet or GOVINDA."""
    _validate_week(week_start, week_end)
    engine = engine or get_engine()
    create_db(engine)

    office_numbers = {}
    for stock_number in office_stock_numbers:
        normalized = _stock_key(stock_number)
        if normalized:
            office_numbers.setdefault(normalized, stock_number.strip())
    with Session(engine) as session:
        deals = (
            session.query(Deal)
            .filter(Deal.deal_date >= week_start, Deal.deal_date <= week_end)
            .order_by(Deal.deal_date, Deal.id)
            .all()
        )

    govinda_numbers = {
        _stock_key(deal.stock_number)
        for deal in deals
        if deal.stock_number is not None and deal.stock_number.strip()
    }
    differences = [
        {
            "missing_from": "office",
            "stock_number": deal.stock_number,
            "deal_id": deal.id,
            "deal_date": deal.deal_date,
            "model": deal.model,
        }
        for deal in deals
        if deal.stock_number
        and _stock_key(deal.stock_number) not in office_numbers
    ]
    differences.extend(
        {
            "missing_from": "govinda",
            "stock_number": stock_number.strip(),
            "deal_id": None,
            "deal_date": None,
            "model": None,
        }
        for normalized, stock_number in office_numbers.items()
        if normalized not in govinda_numbers
    )
    return differences
