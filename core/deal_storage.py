"""Persistence for reviewed deal records."""

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.config import load_config
from core.db import Deal, OnstarRecord, PayComponent
from core.gross import calculate_gross
from core.pay import calculate_deal_pay


def save_reviewed_deal(
    engine: Engine,
    *,
    deal_date: date,
    stock_number: str,
    year: int,
    model: str,
    deal_type: str,
    sale_price: float,
    cost: float,
    trade_allowance: float,
    trade_acv: float,
    back_gross: float,
) -> int:
    """Calculate and save a reviewed deal using the configured gross/pay rules."""
    pay_plan = load_config()["pay_plan"]
    pack = Decimal(str(pay_plan["pack_default"]))
    gross = calculate_gross(
        sale_price,
        cost,
        pack,
        trade_allowance,
        trade_acv,
        back_gross,
        pay_plan["holdback_pct_of_invoice"],
    )
    pay = calculate_deal_pay(
        back_gross,
        pay_plan,
        estimated_front_gross=gross["estimated_front_gross"],
        units=1,
    )

    with Session(engine) as session, session.begin():
        deal = Deal(
            deal_date=deal_date,
            stock_number=stock_number,
            year=year,
            model=model,
            deal_type=deal_type,
            sale_price=Decimal(str(sale_price)),
            cost=Decimal(str(cost)),
            pack=pack,
            holdback=gross["holdback"],
            trade_allowance=Decimal(str(trade_allowance)),
            trade_acv=Decimal(str(trade_acv)),
            front_gross=pay["front_used"],
            back_gross=Decimal(str(back_gross)),
            total_gross=gross["total_gross"],
        )
        session.add(deal)
        session.flush()
        period = deal_date.strftime("%Y-%m")
        for component_name, amount in pay["components"].items():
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
                amount=Decimal("1"),
                pay_period=period,
            )
        )
        return deal.id


def save_deal_entry(
    engine: Engine,
    *,
    deal_date: date,
    stock_number: str,
    deal_type: str = "New",
    year: Optional[int] = None,
    make: Optional[str] = None,
    model: Optional[str] = None,
    trim: Optional[str] = None,
    customer_id: Optional[str] = None,
    sale_price: Optional[Decimal] = None,
    cost: Optional[Decimal] = None,
    pack: Optional[Decimal] = None,
    trade_allowance: Optional[Decimal] = None,
    trade_acv: Optional[Decimal] = None,
    has_trade: bool = False,
    desk_commissionable_front: Optional[Decimal] = None,
    back_gross: Optional[Decimal] = None,
    units: Decimal = Decimal("1"),
    onstar_activated: bool = False,
    onstar_retained: bool = False,
    notes: Optional[str] = None,
) -> tuple[int, bool, list[str]]:
    """Save a reviewed deal while leaving incomplete gross and pay fields NULL."""
    normalized_stock = stock_number.strip()
    if not normalized_stock:
        raise ValueError("Stock number is required")
    if deal_type not in {"New", "Used", "Lease", "Other"}:
        raise ValueError("Select a valid deal type")

    pay_plan = load_config()["pay_plan"]
    missing = [
        name
        for name, value in (
            ("sale_price", sale_price),
            ("cost", cost),
            ("back_gross", back_gross),
            ("pack", pack),
        )
        if value is None
    ]
    if has_trade:
        missing.extend(
            name
            for name, value in (
                ("trade_allowance", trade_allowance),
                ("trade_acv", trade_acv),
            )
            if value is None
        )
    gross_verified = not missing

    gross = None
    deal_pay = None
    if gross_verified:
        gross = calculate_gross(
            sale_price,
            cost,
            pack,
            trade_allowance if has_trade else Decimal("0"),
            trade_acv if has_trade else Decimal("0"),
            back_gross,
            pay_plan["holdback_pct_of_invoice"],
        )
        deal_pay = calculate_deal_pay(
            back_gross,
            pay_plan,
            desk_commissionable_front=desk_commissionable_front,
            estimated_front_gross=gross["estimated_front_gross"],
            units=units,
            onstar_activated=onstar_activated,
            onstar_retained=onstar_retained,
        )

    with Session(engine) as session, session.begin():
        deal = Deal(
            deal_date=deal_date,
            stock_number=normalized_stock,
            customer_id=customer_id.strip() or None if customer_id is not None else None,
            year=year,
            make=make.strip() or None if make is not None else None,
            model=model.strip() or None if model is not None else None,
            trim=trim.strip() or None if trim is not None else None,
            sale_price=sale_price,
            cost=cost,
            pack=pack,
            holdback=gross["holdback"] if gross else None,
            trade_allowance=trade_allowance,
            trade_acv=trade_acv,
            front_gross=(
                deal_pay["front_used"]
                if deal_pay
                else desk_commissionable_front
            ),
            back_gross=back_gross,
            total_gross=gross["total_gross"] if gross else None,
            deal_type=deal_type,
            notes=notes.strip() or None if notes is not None else None,
        )
        session.add(deal)
        session.flush()
        period = deal_date.strftime("%Y-%m")
        if deal_pay:
            for component_name, amount in deal_pay["components"].items():
                session.add(
                    PayComponent(
                        deal_id=deal.id,
                        component_name=component_name,
                        amount=amount,
                        pay_period=period,
                    )
                )
            if onstar_activated:
                session.add(
                    OnstarRecord(
                        deal_id=deal.id,
                        customer_id=deal.customer_id,
                        activation_date=deal_date,
                        commission_amount=Decimal(
                            str(pay_plan["onstar_activation_bonus"])
                        ),
                    )
                )
        session.add(
            PayComponent(
                deal_id=deal.id,
                component_name="units",
                amount=units,
                pay_period=period,
            )
        )
        return deal.id, gross_verified, missing
