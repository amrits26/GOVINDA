"""NHTSA VIN decoding and recall lookup with a local SQLite response cache."""

import json
import logging
import re
import time
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy.exc import SQLAlchemyError

from core.db import get_engine


logger = logging.getLogger(__name__)

VIN_DECODE_URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}"
RECALLS_URL = "https://api.nhtsa.gov/recalls/recallsByVehicle"
_CACHE_TTL_SECONDS = 24 * 60 * 60
_VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")


class NHTSARequestError(RuntimeError):
    """Raised when an NHTSA response cannot be retrieved or decoded."""


def _fetch_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    request = Request(
        f"{url}?{urlencode(params)}",
        headers={"Accept": "application/json", "User-Agent": "GOVINDA/1.0"},
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
        raise NHTSARequestError(
            "NHTSA is temporarily unavailable. Check your connection and try again."
        ) from error
    if not isinstance(payload, dict):
        raise NHTSARequestError("NHTSA returned an unexpected response.")
    return payload


def _cache_read(cache_key: str) -> Optional[dict[str, Any]]:
    engine = get_engine()
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS govinda_nhtsa_cache ("
                "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, cached_at REAL NOT NULL)"
            )
            row = connection.exec_driver_sql(
                "SELECT payload, cached_at FROM govinda_nhtsa_cache WHERE cache_key = ?",
                (cache_key,),
            ).first()
        if row is None or time.time() - float(row.cached_at) > _CACHE_TTL_SECONDS:
            return None
        payload = json.loads(row.payload)
        return payload if isinstance(payload, dict) else None
    except (SQLAlchemyError, json.JSONDecodeError, TypeError, ValueError):
        logger.warning("NHTSA cache read failed; continuing without cached data", exc_info=True)
        return None
    finally:
        engine.dispose()


def _cache_write(cache_key: str, payload: dict[str, Any]) -> None:
    engine = get_engine()
    try:
        serialized = json.dumps(payload)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS govinda_nhtsa_cache ("
                "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, cached_at REAL NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO govinda_nhtsa_cache (cache_key, payload, cached_at) "
                "VALUES (?, ?, ?) ON CONFLICT(cache_key) DO UPDATE SET "
                "payload = excluded.payload, cached_at = excluded.cached_at",
                (cache_key, serialized, time.time()),
            )
    except SQLAlchemyError:
        logger.warning("NHTSA cache write failed", exc_info=True)
    finally:
        engine.dispose()


def _list_results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    results = payload.get("Results", payload.get("results", []))
    if not isinstance(results, list):
        raise NHTSARequestError("NHTSA returned an unexpected result format.")
    return [result for result in results if isinstance(result, dict)]


def _model_year(value: Any) -> Optional[int]:
    try:
        year = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return year if 1886 <= year <= 2100 else None


def decode_vin(vin: str) -> dict[str, Any]:
    """Decode a 17-character VIN using NHTSA's public vPIC API."""
    normalized_vin = str(vin or "").strip().upper()
    if not _VIN_PATTERN.fullmatch(normalized_vin):
        return {
            "status": "error",
            "error": "VIN must be 17 characters and cannot contain I, O, or Q.",
        }

    cache_key = f"decode:{normalized_vin}"
    cached = _cache_read(cache_key)
    if cached is not None:
        return cached

    try:
        payload = _fetch_json(
            VIN_DECODE_URL.format(vin=normalized_vin),
            {"format": "json"},
        )
        results = _list_results(payload)
        if not results:
            raise NHTSARequestError("NHTSA did not return decoded VIN data.")
        row = results[0]
        decoded = {
            "status": "ok",
            "vin": normalized_vin,
            "make": row.get("Make") or None,
            "model": row.get("Model") or None,
            "model_year": _model_year(row.get("ModelYear")),
            "body_class": row.get("BodyClass") or None,
            "vehicle_type": row.get("VehicleType") or None,
            "drive_type": row.get("DriveType") or None,
            "engine_cylinders": row.get("EngineCylinders") or None,
            "fuel_type_primary": row.get("FuelTypePrimary") or None,
            "plant_country": row.get("PlantCountry") or None,
            "error_codes": row.get("ErrorCode") or None,
            "messages": row.get("ErrorText") or None,
        }
    except NHTSARequestError as error:
        logger.warning("NHTSA VIN decode failed: %s", error)
        return {"status": "error", "vin": normalized_vin, "error": str(error)}

    _cache_write(cache_key, decoded)
    return decoded


def get_vehicle_recalls(
    vin: Optional[str] = None,
    make: Optional[str] = None,
    model: Optional[str] = None,
    model_year: Optional[int] = None,
) -> dict[str, Any]:
    """Fetch recalls by VIN or by the required make, model, and model year."""
    if vin is not None and str(vin).strip():
        decoded = decode_vin(vin)
        if decoded.get("status") != "ok":
            return {
                "status": "error",
                "error": decoded.get("error", "VIN could not be decoded."),
            }
        make = make or decoded.get("make")
        model = model or decoded.get("model")
        model_year = model_year or decoded.get("model_year")

    make_value = str(make or "").strip()
    model_value = str(model or "").strip()
    year_value = _model_year(model_year)
    if not make_value or not model_value or year_value is None:
        return {
            "status": "error",
            "error": "Provide a valid VIN or all of make, model, and model_year.",
        }

    cache_key = f"recalls:{year_value}:{make_value.casefold()}:{model_value.casefold()}"
    cached = _cache_read(cache_key)
    if cached is not None:
        return cached

    try:
        payload = _fetch_json(
            RECALLS_URL,
            {"make": make_value, "model": model_value, "modelYear": year_value},
        )
        recalls = _list_results(payload)
    except NHTSARequestError as error:
        logger.warning("NHTSA recall lookup failed: %s", error)
        return {"status": "error", "error": str(error)}

    result = {
        "status": "ok",
        "make": make_value,
        "model": model_value,
        "model_year": year_value,
        "count": len(recalls),
        "recalls": recalls,
    }
    _cache_write(cache_key, result)
    return result
