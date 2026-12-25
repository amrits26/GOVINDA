"""Local extraction and field parsing for dealership deal documents."""

import re
from datetime import date, datetime
from io import BytesIO
from typing import Any, Optional

import pdfplumber


DEAL_FIELDS = (
    "sale_date",
    "stock_number",
    "year",
    "model",
    "sale_price",
    "cost",
    "trade_allowance",
    "trade_acv",
    "back_gross",
)

_MONEY_LABELS = {
    "sale_price": r"(?:sale|selling|cash)\s+price",
    "cost": r"(?:vehicle\s+)?cost|invoice(?:\s+cost)?",
    "trade_allowance": r"trade\s+allowance|allowance",
    "trade_acv": r"(?:trade\s+)?ACV|trade\s+value",
    "back_gross": r"back[\s-]*gross|backend\s+gross|finance\s+reserve",
}


def extract_pdf_text(file_bytes: bytes) -> str:
    """Extract text from every page of a PDF without uploading the document."""
    with pdfplumber.open(BytesIO(file_bytes)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages).strip()


def extract_image_text(file_bytes: bytes, ocr_engine: Optional[Any] = None) -> str:
    """Run local RapidOCR against an image and return recognized text."""
    if ocr_engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as error:
            raise RuntimeError(
                "Local image OCR is unavailable. Install the project requirements and retry."
            ) from error
        ocr_engine = RapidOCR()

    result, _ = ocr_engine(file_bytes)
    if not result:
        return ""
    return "\n".join(item[1] for item in result if len(item) > 1 and item[1]).strip()


def _extract_money(text: str, label_pattern: str) -> Optional[float]:
    pattern = (
        rf"(?im)^\s*(?:{label_pattern})\s*(?:amount)?\s*(?:[:#=-]\s*)?"
        r"\$?\s*(-?\d[\d,]*(?:\.\d{1,2})?)\b"
    )
    match = re.search(pattern, text)
    if match is None:
        return None
    return float(match.group(1).replace(",", ""))


def parse_deal_fields(text: str) -> dict[str, Any]:
    """Extract labeled deal values from text; leave uncertain/missing values blank."""
    stock_match = re.search(
        r"(?im)^\s*(?:stock(?:\s*(?:number|no\.?|#))?|unit\s*#)\s*[:#=-]\s*"
        r"([A-Z0-9][A-Z0-9-]*)\b",
        text,
    )
    year_match = re.search(
        r"(?im)^\s*(?:model\s+)?year\s*[:#=-]\s*((?:19|20)\d{2})\b", text
    ) or re.search(
        r"(?im)^\s*(?:vehicle|model)\s*[:#=-].*?\b((?:19|20)\d{2})\b", text
    )
    model_match = re.search(
        r"(?im)^\s*(?:vehicle\s+)?model\s*[:#=-]\s*"
        r"(?:(?:19|20)\d{2}\s+)?(?:chevrolet\s+|chevy\s+)?"
        r"([A-Z][A-Z0-9 -]*?)(?:\s{2,}|$)",
        text,
    )
    vehicle_model_match = re.search(
        r"(?im)^\s*vehicle\s*[:#=-]\s*(?:(?:19|20)\d{2}\s+)?"
        r"(?:chevrolet\s+|chevy\s+)?([A-Z][A-Z0-9 -]*?)(?:\s{2,}|$)",
        text,
    )
    if model_match:
        model = model_match.group(1).strip()
    elif vehicle_model_match:
        model = vehicle_model_match.group(1).strip()
    else:
        model = ""
    sale_date_match = re.search(
        r"\bsale\s+date\s*[:#=-]\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"
        r"|\bdate\s+of\s+sale\s*[:#=-]\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
        text,
        re.I,
    )
    extracted_sale_date = None
    if sale_date_match:
        raw_date = sale_date_match.group(1) or sale_date_match.group(2)
        for date_format in ("%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y"):
            try:
                extracted_sale_date = datetime.strptime(raw_date, date_format).date()
                break
            except ValueError:
                continue
    result: dict[str, Any] = {
        "sale_date": extracted_sale_date,
        "stock_number": stock_match.group(1) if stock_match else "",
        "year": int(year_match.group(1)) if year_match else None,
        "model": model,
    }
    for field, label in _MONEY_LABELS.items():
        result[field] = _extract_money(text, label)
    return {field: result[field] for field in DEAL_FIELDS}
