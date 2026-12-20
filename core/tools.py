"""Allowlisted deterministic and data lookup tools for GOVINDA's agent loop."""

import json
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from core.config import load_config
from core.coaching import (
    get_coaching_insights as build_coaching_insights,
    propose_coaching_insight,
)
from core.db import Deal, Followup, PayComponent, create_db, get_engine
from core.finance_math import (
    calculate_break_even,
    calculate_lease_payment,
    calculate_loan_payment,
    calculate_trade_equity,
)
from core.gross import calculate_gross, calculate_monthly_gross
from core.inventory import search_inventory as query_inventory
from core.memory import remember_fact, search_memories
from core.nhtsa import decode_vin, get_vehicle_recalls
from core.pay import (
    calculate_deal_pay,
    calculate_monthly_pay,
    calculate_projected_deal_pay,
    calculate_volume_bonus,
)
from core.rag import search_knowledge


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "calculate_loan_payment",
            "description": "Calculate a fixed-payment loan from principal, annual APR, and term; returns payment, total interest, and formula audit trail.",
            "parameters": {
                "type": "object",
                "properties": {
                    "principal": {"type": "number", "minimum": 0, "description": "Amount financed before interest, in currency units."},
                    "annual_apr": {"type": "number", "minimum": 0, "maximum": 100, "description": "Annual percentage rate, expressed as a percent (for example, 6.5)."},
                    "term_months": {"type": "integer", "minimum": 1, "description": "Number of monthly payments."},
                },
                "required": ["principal", "annual_apr", "term_months"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_lease_payment",
            "description": "Calculate estimated lease depreciation, rent charge, monthly payment, and total paid; excludes taxes and other fees.",
            "parameters": {
                "type": "object",
                "properties": {
                    "msrp": {"type": "number", "minimum": 0, "description": "Vehicle MSRP in currency units."},
                    "residual_percent": {"type": "number", "minimum": 0, "maximum": 100, "description": "Lease residual as a percent of MSRP."},
                    "money_factor": {"type": "number", "minimum": 0, "description": "Lease money factor, not an APR."},
                    "term_months": {"type": "integer", "minimum": 1, "description": "Lease term in months."},
                    "down_payment": {"type": "number", "minimum": 0, "description": "Capitalized-cost reduction paid up front; defaults to zero."},
                },
                "required": ["msrp", "residual_percent", "money_factor", "term_months"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_trade_equity",
            "description": "Calculate trade-in equity as market value minus the required lender payoff.",
            "parameters": {
                "type": "object",
                "properties": {
                    "market_value": {"type": "number", "minimum": 0, "description": "Estimated trade-in market value."},
                    "amount_owed": {"type": "number", "minimum": 0, "description": "Current lender payoff amount; required for a valid equity calculation."},
                },
                "required": ["market_value", "amount_owed"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_break_even",
            "description": "Estimate when EV fuel savings recover its purchase-price premium over a gas vehicle; returns no finite mileage when EV operating savings are not positive.",
            "parameters": {
                "type": "object",
                "properties": {
                    "electric_vehicle_price": {"type": "number", "minimum": 0, "description": "EV purchase price."},
                    "gas_vehicle_price": {"type": "number", "minimum": 0, "description": "Comparable gas vehicle purchase price."},
                    "electric_vehicle_mpge": {"type": "number", "exclusiveMinimum": 0, "description": "EV efficiency in miles per gallon equivalent."},
                    "gas_vehicle_mpg": {"type": "number", "exclusiveMinimum": 0, "description": "Gas vehicle fuel efficiency in miles per gallon."},
                    "gasoline_cost_per_gallon": {"type": "number", "minimum": 0, "description": "Gasoline price per gallon."},
                    "electricity_cost_per_kwh": {"type": "number", "minimum": 0, "description": "Electricity price per kilowatt-hour."},
                    "annual_mileage": {"type": "integer", "minimum": 1, "description": "Expected miles driven per year; defaults to 12000."},
                },
                "required": [
                    "electric_vehicle_price",
                    "gas_vehicle_price",
                    "electric_vehicle_mpge",
                    "gas_vehicle_mpg",
                    "gasoline_cost_per_gallon",
                    "electricity_cost_per_kwh",
                ],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "decode_vin",
            "description": "Decode a vehicle identification number using NHTSA's public vPIC data; results are cached locally.",
            "parameters": {
                "type": "object",
                "properties": {
                    "vin": {"type": "string", "description": "17-character VIN; letters I, O, and Q are not valid VIN characters."},
                },
                "required": ["vin"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_vehicle_recalls",
            "description": "Look up NHTSA recalls by VIN or by make, model, and model year; recall results are cached locally.",
            "parameters": {
                "type": "object",
                "properties": {
                    "vin": {"type": "string", "description": "Optional 17-character VIN to decode for a recall search."},
                    "make": {"type": "string", "description": "Vehicle make; required with model and model_year when VIN is omitted."},
                    "model": {"type": "string", "description": "Vehicle model; required with make and model_year when VIN is omitted."},
                    "model_year": {"type": "integer", "minimum": 1886, "maximum": 2100, "description": "Vehicle model year; required with make and model when VIN is omitted."},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_fact",
            "description": "Propose a memory for user approval. This never saves by itself; the user must explicitly approve it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "category": {"type": "string"},
                    "source": {"type": "string", "enum": ["user_defined", "inferred"]},
                },
                "required": ["content", "category"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_coaching_insights",
            "description": "Review recent daily scorecard trends and user-approved coaching insights.",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "minimum": 1, "maximum": 90}
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_coaching_insight",
            "description": "Propose a coaching insight for user approval. This does not save until the user approves it in the UI.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": ["skill", "activity", "mindset"],
                    },
                    "content": {"type": "string"},
                },
                "required": ["category", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_memories",
            "description": "Search user-approved persistent memories for relevant facts.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "Search local PDF, TXT, and Markdown knowledge documents; return source citations for each match.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_monthly_stats",
            "description": "Summarize saved deal gross, recorded pay, units, and progress toward the next volume tier for a month.",
            "parameters": {
                "type": "object",
                "properties": {
                    "month": {"type": "integer", "minimum": 1, "maximum": 12},
                    "year": {"type": "integer", "minimum": 2000, "maximum": 2200},
                },
                "required": ["month", "year"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_active_followups",
            "description": "List incomplete follow-ups with customer nickname, due date, and reason.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_deals",
            "description": "List recent saved deals with date, model, front gross, and total gross.",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 50}},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_inventory",
            "description": "Search locally imported Imperial Chevrolet inventory. Returns matching vehicles only; never invent vehicle availability.",
            "parameters": {
                "type": "object",
                "properties": {
                    "model": {"type": "string"},
                    "max_price": {"type": "number", "minimum": 0},
                    "condition": {"type": "string", "enum": ["new", "used"]},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_new_deal",
            "description": "Prepare a deal draft. The user must review and confirm before it is saved. Formula-based pay is provisional unless desk commissionable front is supplied.",
            "parameters": {
                "type": "object",
                "properties": {
                    "stock_number": {"type": "string"},
                    "year": {"type": "integer"},
                    "model": {"type": "string"},
                    "sale_price": {"type": "number"},
                    "cost": {"type": "number"},
                    "trade_allowance": {"type": "number", "default": 0},
                    "trade_acv": {"type": "number", "default": 0},
                    "back_gross": {"type": "number", "default": 0},
                    "desk_commissionable_front": {"type": "number"},
                },
                "required": ["stock_number", "year", "model", "sale_price", "cost"],
                "additionalProperties": False,
            },
        },
    },
]


def _engine():
    engine = get_engine()
    create_db(engine)
    return engine


def _to_float(value: Optional[Decimal]) -> float:
    return float(value or Decimal("0"))


def _month_bounds(month: int, year: int) -> tuple[date, date]:
    if not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")
    if not 2000 <= year <= 2200:
        raise ValueError("year must be between 2000 and 2200")
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)
    return start, end


def calculate_monthly_stats(month: int, year: int) -> dict:
    """Return saved gross/pay totals and the next configured volume tier."""
    try:
        start, end = _month_bounds(month, year)
        config = load_config()
        tiers = config["pay_plan"]["volume_bonus_tiers"]
        with Session(_engine()) as session:
            deals = (
                session.query(Deal)
                .filter(Deal.deal_date >= start, Deal.deal_date < end)
                .all()
            )
            components = (
                session.query(PayComponent)
                .join(Deal, PayComponent.deal_id == Deal.id)
                .filter(Deal.deal_date >= start, Deal.deal_date < end)
                .all()
            )

        deal_pay = [
            component.amount
            for component in components
            if component.component_name not in {"units", "csi_bonus", "volume_bonus"}
            and component.amount is not None
        ]
        units = [
            component.amount
            for component in components
            if component.component_name == "units" and component.amount is not None
        ]
        csi_amounts = [
            component.amount
            for component in components
            if component.component_name == "csi_bonus" and component.amount is not None
        ]
        csi_bonus = sum(csi_amounts, Decimal("0"))
        pay_result = calculate_monthly_pay(
            deal_pay,
            units,
            tiers,
            csi_gate_met=csi_bonus > 0,
            csi_bonus=csi_bonus,
        )
        gross_result = calculate_monthly_gross(
            deal.total_gross for deal in deals if deal.total_gross is not None
        )
        front_gross = sum((deal.front_gross or Decimal("0") for deal in deals), Decimal("0"))
        back_gross = sum((deal.back_gross or Decimal("0") for deal in deals), Decimal("0"))
        tier_result = calculate_volume_bonus(units, tiers)
        current_units = float(tier_result["units_total"])
        next_tiers = sorted(
            (float(tier["units"]) for tier in tiers if float(tier["units"]) > current_units)
        )
        if next_tiers:
            target = next_tiers[0]
            progress = (
                f"{current_units:g}/{target:g} units; "
                f"{max(target - current_units, 0):g} to next tier"
            )
        elif tiers:
            top_tier = max(float(tier["units"]) for tier in tiers)
            progress = f"Top volume tier ({top_tier:g} units) reached"
        else:
            progress = "No volume tiers configured"

        return {
            "units": current_units,
            "front_gross": _to_float(front_gross),
            "back_gross": _to_float(back_gross),
            "total_gross": _to_float(gross_result["monthly_gross"]),
            "total_pay": _to_float(pay_result["pay_total"]),
            "next_tier_progress": progress,
            "audit_trail": [
                *gross_result["audit_trail"],
                *pay_result["audit_trail"],
                f"Monthly front gross = {front_gross}.",
                f"Monthly back gross = {back_gross}.",
            ],
        }
    except Exception:
        return {
            "units": 0.0,
            "front_gross": 0.0,
            "back_gross": 0.0,
            "total_gross": 0.0,
            "total_pay": 0.0,
            "next_tier_progress": "Unavailable",
            "error": "Monthly stats could not be loaded. Check the month, year, configuration, or local database.",
        }


def get_active_followups() -> list:
    """Return all incomplete follow-ups without exposing customer names or contact data."""
    try:
        with Session(_engine()) as session:
            followups = (
                session.query(Followup)
                .filter(Followup.completed.is_(False))
                .order_by(Followup.due_date.asc())
                .all()
            )
        return [
            {
                "customer_id": followup.customer_id,
                "due_date": followup.due_date.isoformat() if followup.due_date else None,
                "reason": followup.reason,
            }
            for followup in followups
        ]
    except Exception:
        return [{"error": "Active follow-ups could not be loaded from the local database."}]


def get_recent_deals(limit: int = 5) -> list:
    """Return a bounded list of recent deals with only the requested fields."""
    try:
        bounded_limit = max(1, min(int(limit), 50))
        with Session(_engine()) as session:
            deals = (
                session.query(Deal)
                .order_by(Deal.deal_date.desc(), Deal.id.desc())
                .limit(bounded_limit)
                .all()
            )
        return [
            {
                "date": deal.deal_date.isoformat() if deal.deal_date else None,
                "model": deal.model,
                "front_gross": _to_float(deal.front_gross),
                "total_gross": _to_float(deal.total_gross),
            }
            for deal in deals
        ]
    except Exception:
        return [{"error": "Recent deals could not be loaded from the local database."}]


def get_coaching_insights(days: int = 7) -> dict:
    """Return recent check-in trends and approved coaching insights."""
    return build_coaching_insights(days=days, engine=_engine())


def search_inventory(
    model: Optional[str] = None,
    max_price: Optional[float] = None,
    condition: Optional[str] = None,
) -> list[dict]:
    """Return up to ten matching locally imported vehicles."""
    vehicles = query_inventory(
        model=model,
        max_price=max_price,
        condition=condition,
        engine=_engine(),
    )
    return [
        {
            "stock_number": vehicle["stock_number"],
            "year": vehicle["year"],
            "model": vehicle["model"],
            "trim": vehicle["trim"],
            "price": (
                float(vehicle["price"]) if vehicle["price"] is not None else None
            ),
            "days_on_lot": vehicle["days_on_lot"],
        }
        for vehicle in vehicles[:10]
    ]


def log_new_deal(
    stock_number: str,
    year: int,
    model: str,
    sale_price: float,
    cost: float,
    trade_allowance: float = 0,
    trade_acv: float = 0,
    back_gross: float = 0,
    *,
    desk_commissionable_front: Optional[float] = None,
    confirmed: bool = False,
) -> str:
    """Prepare a deal for user review, or persist it after explicit confirmation."""
    try:
        config = load_config()
        pay_plan = config["pay_plan"]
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
            desk_commissionable_front=desk_commissionable_front,
            estimated_front_gross=gross["estimated_front_gross"],
            units=1,
        )

        if not confirmed:
            return json.dumps(
                {
                    "status": "confirmation_required",
                    "stock_number": stock_number,
                    "year": year,
                    "model": model,
                    "sale_price": _to_float(Decimal(str(sale_price))),
                    "cost": _to_float(Decimal(str(cost))),
                    "pack": _to_float(pack),
                    "trade_allowance": _to_float(Decimal(str(trade_allowance))),
                    "trade_acv": _to_float(Decimal(str(trade_acv))),
                    "back_gross": _to_float(Decimal(str(back_gross))),
                    "house_holdback": _to_float(gross["holdback"]),
                    "formula_front_estimate": _to_float(gross["estimated_front_gross"]),
                    "total_gross": _to_float(gross["total_gross"]),
                    "desk_commissionable_front": (
                        None
                        if desk_commissionable_front is None
                        else float(desk_commissionable_front)
                    ),
                    "pay_basis": pay["front_source"],
                    "projected_deal_pay": _to_float(pay["pay_total"]),
                    "message": "Draft calculated but not saved. User review and confirmation are required.",
                }
            )

        deal_date = date.today()
        month_start, month_end = _month_bounds(deal_date.month, deal_date.year)
        with Session(_engine()) as session:
            with session.begin():
                existing_components = (
                    session.query(PayComponent)
                    .join(Deal, PayComponent.deal_id == Deal.id)
                    .filter(Deal.deal_date >= month_start, Deal.deal_date < month_end)
                    .all()
                )
                existing_units = [
                    component.amount
                    for component in existing_components
                    if component.component_name == "units" and component.amount is not None
                ]
                tiers = pay_plan["volume_bonus_tiers"]
                previous_bonus = calculate_volume_bonus(existing_units, tiers)["volume_bonus"]
                projected_bonus = calculate_volume_bonus([*existing_units, 1], tiers)["volume_bonus"]
                projected_pay = calculate_projected_deal_pay(
                    pay["pay_total"], previous_bonus, projected_bonus
                )["projected_deal_pay"]

                deal = Deal(
                    deal_date=deal_date,
                    stock_number=stock_number,
                    year=year,
                    make=None,
                    model=model,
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

        return (
            f"Successfully logged deal {stock_number}. "
            f"Projected pay: ${float(projected_pay):,.2f}."
        )
    except Exception:
        return "Deal could not be logged. Check the supplied fields, pay-plan config, or local database."


TOOL_FUNCTIONS = {
    "calculate_loan_payment": calculate_loan_payment,
    "calculate_lease_payment": calculate_lease_payment,
    "calculate_trade_equity": calculate_trade_equity,
    "calculate_break_even": calculate_break_even,
    "decode_vin": decode_vin,
    "get_vehicle_recalls": get_vehicle_recalls,
    "remember_fact": remember_fact,
    "get_coaching_insights": get_coaching_insights,
    "save_coaching_insight": propose_coaching_insight,
    "search_memories": search_memories,
    "search_knowledge": search_knowledge,
    "calculate_monthly_stats": calculate_monthly_stats,
    "get_active_followups": get_active_followups,
    "get_recent_deals": get_recent_deals,
    "search_inventory": search_inventory,
    "log_new_deal": log_new_deal,
}