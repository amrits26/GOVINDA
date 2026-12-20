"""Local inventory import, lookup, and limited public recommendation fetch."""

import csv
import json
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional
from urllib.request import Request, urlopen

from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import Inventory, create_db, get_engine


logger = logging.getLogger(__name__)

RECOMMENDATIONS_URL = (
    "https://www.imperialcars.com/api/widget/ws-rec-vehicles/"
    "vehicles-recommendations/imperialcars"
)

FIELD_ALIASES = {
    "stock_number": (
        "stocknumber",
        "stock",
        "stockno",
        "stockid",
        "stocknum",
        "unitnumber",
        "unitno",
    ),
    "vin": ("vin", "vehicleidentificationnumber"),
    "year": ("year", "modelyear", "vehicleyear", "modelyr"),
    "make": ("make", "manufacturer", "brand"),
    "model": ("model", "modelname", "vehiclemodel", "vehiclename"),
    "trim": ("trim", "trimlevel", "series", "grade"),
    "condition": ("condition", "newused", "vehiclecondition", "inventorytype"),
    "price": (
        "price",
        "askingprice",
        "internetprice",
        "saleprice",
        "stickerprice",
        "msrp",
        "listprice",
    ),
    "mileage": ("mileage", "odometer", "odometerreading", "miles", "milesdriven"),
    "exterior_color": ("exteriorcolor", "extcolor", "color", "colour"),
    "days_on_lot": ("daysonlot", "daysininventory", "inventorydays"),
}
VEHICLE_LIST_KEYS = ("vehicles", "recommendations", "results", "data")
VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")


def _column_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _header_mapping(headers: list[str]) -> dict[str, str]:
    normalized_headers = {_column_key(header): header for header in headers if header}
    mapping = {}
    for field, aliases in FIELD_ALIASES.items():
        for alias in aliases:
            if alias in normalized_headers:
                mapping[field] = normalized_headers[alias]
                break
    return mapping


def _text_value(value: object) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def _integer_value(value: object, field: str) -> Optional[int]:
    text = _text_value(value)
    if text is None:
        return None
    try:
        number = Decimal(text.replace(",", ""))
    except InvalidOperation as error:
        raise ValueError(f"{field} must be a whole number") from error
    if not number.is_finite() or number != number.to_integral_value():
        raise ValueError(f"{field} must be a whole number")
    return int(number)


def _price_value(value: object) -> Optional[Decimal]:
    text = _text_value(value)
    if text is None:
        return None
    cleaned = text.replace("$", "").replace(",", "").strip()
    try:
        price = Decimal(cleaned)
    except InvalidOperation as error:
        raise ValueError("price must be a number") from error
    if not price.is_finite() or price < 0:
        raise ValueError("price must be a finite nonnegative number")
    return price


def _condition_value(value: object) -> Optional[str]:
    text = _text_value(value)
    if text is None:
        return None
    normalized = _column_key(text)
    if normalized == "new":
        return "new"
    if normalized in {"used", "preowned", "certifiedpreowned", "cpo"}:
        return "used"
    raise ValueError("condition must be new or used")


def _normalize_vehicle(
    row: dict, mapping: dict[str, str], *, require_stock: bool
) -> dict:
    normalized = {
        field: _text_value(row.get(header))
        for field, header in mapping.items()
        if field
        not in {
            "year",
            "price",
            "mileage",
            "days_on_lot",
            "condition",
        }
    }
    stock_number = normalized.get("stock_number")
    if require_stock and not stock_number:
        raise ValueError("stock number is required")
    if stock_number:
        normalized["stock_number"] = stock_number.upper()
    vin = normalized.get("vin")
    if vin:
        normalized["vin"] = vin.upper() if VIN_PATTERN.fullmatch(vin.upper()) else None
    for field in ("year", "mileage", "days_on_lot"):
        if field in mapping:
            normalized[field] = _integer_value(row.get(mapping[field]), field)
    if "price" in mapping:
        normalized["price"] = _price_value(row.get(mapping["price"]))
    if "condition" in mapping:
        normalized["condition"] = _condition_value(row.get(mapping["condition"]))
    return normalized


def _read_inventory_csv(file_path: str) -> tuple[list[str], list[dict]]:
    with open(file_path, "r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if not reader.fieldnames:
            raise ValueError("CSV file must include a header row")
        mapping = _header_mapping(reader.fieldnames)
        if "stock_number" not in mapping:
            raise ValueError("CSV must include a stock number column")
        records = []
        for line_number, row in enumerate(reader, start=2):
            records.append((line_number, row, mapping))
        return reader.fieldnames, records


def import_inventory_csv(file_path: str, *, engine: Optional[Engine] = None) -> dict:
    """Import or update inventory rows from a DMS/admin CSV export."""
    result = {"imported": 0, "updated": 0, "skipped": 0, "errors": []}
    try:
        _headers, rows = _read_inventory_csv(file_path)
    except (OSError, UnicodeDecodeError, csv.Error, ValueError) as error:
        result["errors"].append(str(error))
        return result

    engine = engine or get_engine()
    create_db(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session, session.begin():
        for line_number, raw_row, mapping in rows:
            if not any(_text_value(value) for value in raw_row.values()):
                result["skipped"] += 1
                continue
            try:
                vehicle = _normalize_vehicle(raw_row, mapping, require_stock=True)
            except ValueError as error:
                result["skipped"] += 1
                result["errors"].append(f"Row {line_number}: {error}")
                continue
            raw_vin = _text_value(raw_row.get(mapping["vin"])) if "vin" in mapping else None
            if raw_vin and vehicle.get("vin") is None:
                logger.warning(
                    "Ignoring invalid inventory VIN on row %s; expected 17 valid VIN characters",
                    line_number,
                )

            existing = (
                session.query(Inventory)
                .filter(func.lower(Inventory.stock_number) == vehicle["stock_number"].lower())
                .one_or_none()
            )
            if existing is None:
                existing = Inventory(
                    stock_number=vehicle["stock_number"],
                    source="csv",
                    last_seen_at=now,
                )
                session.add(existing)
                result["imported"] += 1
            else:
                result["updated"] += 1
                existing.stock_number = vehicle["stock_number"]
                existing.source = "csv"
                existing.last_seen_at = now

            for field in FIELD_ALIASES:
                if field in mapping:
                    setattr(existing, field, vehicle.get(field))
    return result


def _extract_vehicle_rows(payload: object) -> Optional[list[dict]]:
    if isinstance(payload, list):
        candidates = payload
    elif isinstance(payload, dict):
        candidates = None
        for key in VEHICLE_LIST_KEYS:
            value = payload.get(key)
            if isinstance(value, list):
                candidates = value
                break
            if isinstance(value, dict):
                nested = _extract_vehicle_rows(value)
                if nested is not None:
                    candidates = nested
                    break
        if candidates is None:
            return None
    else:
        return None

    vehicles = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        mapping = _header_mapping(list(candidate))
        if not any(field in mapping for field in ("stock_number", "make", "model")):
            continue
        vehicle = _normalize_vehicle(candidate, mapping, require_stock=False)
        vehicle["source"] = "web"
        vehicles.append(vehicle)
    return vehicles if vehicles or not candidates else None


def fetch_recommendations() -> list[dict]:
    """Fetch published recommendations and log then propagate request failures."""
    try:
        request = Request(
            RECOMMENDATIONS_URL,
            headers={"Accept": "application/json", "User-Agent": "GOVINDA-inventory/1.0"},
        )
        with urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        vehicles = _extract_vehicle_rows(payload)
        if vehicles is None:
            raise ValueError("The recommendation response had an unrecognized format.")
        return vehicles
    except Exception:
        logger.exception("Public inventory recommendation fetch failed")
        raise


def inventory_to_dict(vehicle: Inventory) -> dict:
    return {
        "id": vehicle.id,
        "stock_number": vehicle.stock_number,
        "vin": vehicle.vin,
        "year": vehicle.year,
        "make": vehicle.make,
        "model": vehicle.model,
        "trim": vehicle.trim,
        "condition": vehicle.condition,
        "price": vehicle.price,
        "mileage": vehicle.mileage,
        "exterior_color": vehicle.exterior_color,
        "days_on_lot": vehicle.days_on_lot,
        "source": vehicle.source,
        "last_seen_at": vehicle.last_seen_at,
    }


def search_inventory(
    make: Optional[str] = None,
    model: Optional[str] = None,
    year_min: Optional[int] = None,
    year_max: Optional[int] = None,
    max_price: Optional[float] = None,
    condition: Optional[str] = None,
    *,
    engine: Optional[Engine] = None,
) -> list[dict]:
    """Search locally imported inventory using optional case-insensitive filters."""
    if condition is not None and condition.casefold() not in {"new", "used"}:
        raise ValueError("condition must be new or used")
    if year_min is not None and year_max is not None and year_min > year_max:
        raise ValueError("year_min must be less than or equal to year_max")
    if max_price is not None:
        max_price_value = Decimal(str(max_price))
        if not max_price_value.is_finite() or max_price_value < 0:
            raise ValueError("max_price must be a finite nonnegative amount")
    else:
        max_price_value = None

    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        query = session.query(Inventory)
        if make and make.strip():
            query = query.filter(Inventory.make.ilike(f"%{make.strip()}%"))
        if model and model.strip():
            query = query.filter(Inventory.model.ilike(f"%{model.strip()}%"))
        if year_min is not None:
            query = query.filter(Inventory.year >= year_min)
        if year_max is not None:
            query = query.filter(Inventory.year <= year_max)
        if max_price_value is not None:
            query = query.filter(Inventory.price <= max_price_value)
        if condition is not None:
            query = query.filter(Inventory.condition == condition.casefold())
        vehicles = query.order_by(Inventory.year.desc(), Inventory.stock_number).all()
        return [inventory_to_dict(vehicle) for vehicle in vehicles]
