"""Persistence for reviewed deal records."""

from datetime import date
from decimal import Decimal

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.config import load_config
from core.db import Deal, PayComponent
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
