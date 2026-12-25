"""Locally OCR and extract fields from Imperial P&S deal packets."""

import csv
import re
from pathlib import Path
from io import BytesIO

import pdfplumber


SOURCE_DIR = Path("data/P&S")
OUTPUT_DIR = Path("data/deals_current_month")
RAW_TEXT_DIR = OUTPUT_DIR / "raw_text"

COLUMNS = (
    "deal_id",
    "source_file",
    "store",
    "stock_no",
    "vin",
    "sale_date",
    "model",
    "sale_price",
    "trade_allowance",
    "front_gross",
    "backend_gross",
    "counts_toward_units",
    "date_candidates",
    "notes",
)

OVERRIDE_FIELDS = (
    "deal_id",
    "store",
    "sale_date",
    "stock_no",
    "vin",
    "model",
    "sale_price",
    "trade_allowance",
    "front_gross",
    "backend_gross",
    "counts_toward_units",
    "notes",
)


def _clean_label_value(text: str, patterns: tuple[str, ...]) -> str:
    for pattern in patterns:
        match = re.search(
            rf"(?im)^\s*(?:{pattern})\s*(?:number|no\.?|#)?\s*[:#=-]?\s*([A-Z0-9][A-Z0-9 .-]*?)\s*$",
            text,
        )
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip(" .-")
    return ""


def _money(text: str, patterns: tuple[str, ...]) -> str:
    for pattern in patterns:
        match = re.search(
            rf"(?im)^\s*(?:{pattern})\s*(?:[:#=-]\s*)?\$?\s*(-?\d[\d,]*(?:\.\d{{1,2}})?)\b",
            text,
        )
        if match:
            return match.group(1).replace(",", "")
    return ""


def classify_page(text: str) -> str:
    lower = text.lower()
    ps_terms = (
        "purchase and sale",
        "purchase & sale",
        "sale price",
        "trade allowance",
        "buyer",
        "seller",
    )
    non_ps_terms = ("we owe", "we-owe", "rta", "registration", "title application")
    ps_score = sum(term in lower for term in ps_terms)
    non_ps_score = sum(term in lower for term in non_ps_terms)
    if ps_score >= 2 and ps_score > non_ps_score:
        return "purchase_sale"
    if "front gross" in lower or "back gross" in lower or "backend gross" in lower:
        return "gross_worksheet"
    if non_ps_score:
        return "supporting"
    return "unknown"


def parse_packet_text(pages: list[tuple[int, str]]) -> dict[str, str]:
    ps_pages = [text for _, text in pages if classify_page(text) == "purchase_sale"]
    gross_pages = [
        text for _, text in pages if classify_page(text) in {"purchase_sale", "gross_worksheet"}
    ]
    primary = "\n".join(ps_pages) if ps_pages else "\n".join(
        text for _, text in pages if classify_page(text) == "unknown"
    )
    gross_text = "\n".join(gross_pages)

    vin_match = re.search(r"\b[A-HJ-NPR-Z0-9]{17}\b", primary.upper())
    stock_no = _clean_label_value(
        primary,
        ("stock(?:\\s*(?:number|no\\.?|#))?", "unit\\s*(?:number|no\\.?|#)", "stock"),
    )
    model = _clean_label_value(
        primary,
        ("vehicle\\s+model", "model", "vehicle"),
    )
    model = re.sub(r"(?i)^(?:(?:19|20)\d{2}\s+)?(?:chevrolet|chevy)\s*", "", model)

    date_candidates = []
    for match in re.findall(r"\b(?:0?[1-9]|1[0-2])[-/](?:0?[1-9]|[12]\d|3[01])[-/](?:19|20)\d{2}\b", primary):
        date_candidates.append(match)
    for match in re.findall(r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[ -]\d{1,2},?[ ,](?:19|20)\d{2}\b", primary):
        date_candidates.append(match)
    date_candidates = list(dict.fromkeys(date_candidates))

    sale_date = ""
    sale_date_match = re.search(
        r"(?im)^\s*(?:sale|sold|contract|delivery)\s*(?:date)?\s*[:#=-]?\s*"
        r"(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/]((?:19|20)\d{2})\b",
        primary,
    )
    if sale_date_match:
        sale_date = f"{sale_date_match.group(3)}-{sale_date_match.group(1).zfill(2)}-{sale_date_match.group(2).zfill(2)}"

    deal_id = _clean_label_value(primary, ("deal(?:\\s*(?:number|no\\.?|#))?", "deal\\s*id"))
    return {
        "deal_id": deal_id,
        "stock_no": stock_no,
        "vin": vin_match.group(0) if vin_match else "",
        "sale_date": sale_date,
        "model": model,
        "sale_price": _money(primary, ("sale\\s+price", "selling\\s+price", "cash\\s+price")),
        "trade_allowance": _money(primary, ("trade\\s+allowance", "allowance")),
        "front_gross": _money(gross_text, ("front\\s*(?:end)?\\s*gross",)),
        "backend_gross": _money(
            gross_text,
            ("back\\s*(?:end)?\\s*-?\\s*gross", "backend\\s+gross", "finance\\s+reserve"),
        ),
        "date_candidates": "; ".join(date_candidates),
    }


def _ocr_page(pdf_page, ocr_engine) -> str:
    image = pdf_page.to_image(resolution=300).original
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    result, _ = ocr_engine(buffer.getvalue())
    if not result:
        return ""
    return "\n".join(item[1] for item in result if len(item) > 1 and item[1]).strip()


def load_manual_overrides(path: Path) -> dict[str, dict[str, str]]:
    overrides: dict[str, dict[str, str]] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "source_file" not in reader.fieldnames:
            raise ValueError(f"{path} must include a source_file column")
        for row in reader:
            source_file = (row.get("source_file") or "").strip()
            if not source_file:
                continue
            if source_file in overrides:
                raise ValueError(f"{path} contains duplicate source_file entries")
            overrides[source_file] = {
                field: (row.get(field) or "").strip()
                for field in OVERRIDE_FIELDS
            }
    return overrides


def apply_manual_overrides(
    row: dict[str, str], overrides: dict[str, str]
) -> dict[str, str]:
    merged = row.copy()
    for field in OVERRIDE_FIELDS:
        if field in overrides:
            merged[field] = overrides[field].strip()
    return merged


def print_completeness(rows: list[dict[str, str]]) -> None:
    for field in (
        "vin",
        "stock_no",
        "sale_date",
        "model",
        "sale_price",
        "trade_allowance",
        "front_gross",
        "backend_gross",
        "store",
    ):
        complete = sum(bool(row.get(field, "").strip()) for row in rows)
        print(f"{field}: OK={complete} BLANK={len(rows) - complete}")


def list_source_pdfs(source_dir: Path) -> list[Path]:
    return sorted(source_dir.glob("*.pdf"), key=lambda path: path.name.lower())


# Current unit policy for a later import: eight packet-backed deals count at Imperial;
# the other-store Ford is a separate non-counting manual row. A confirmed missing ninth
# Imperial deal is a separate counting manual row. Do not apply these counts automatically.
def main() -> None:
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as error:
        raise SystemExit(
            "Local OCR unavailable: install rapidocr-onnxruntime before running extraction."
        ) from error

    ocr_engine = RapidOCR()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_TEXT_DIR.mkdir(parents=True, exist_ok=True)
    manual_overrides = load_manual_overrides(OUTPUT_DIR / "manual_overrides.csv")

    rows = []
    warnings = []
    pdf_files = list_source_pdfs(SOURCE_DIR)

    for pdf_path in pdf_files:
        deal_dir = RAW_TEXT_DIR / pdf_path.stem
        deal_dir.mkdir(parents=True, exist_ok=True)
        pages = []
        with pdfplumber.open(pdf_path) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                text = _ocr_page(page, ocr_engine)
                (deal_dir / f"page_{page_number}.txt").write_text(text, encoding="utf-8")
                pages.append((page_number, text))

        fields = parse_packet_text(pages)
        row = apply_manual_overrides(
            {
                "deal_id": fields["deal_id"],
                "source_file": pdf_path.name,
                "store": "",
                "stock_no": fields["stock_no"],
                "vin": fields["vin"],
                "sale_date": fields["sale_date"],
                "model": fields["model"],
                "sale_price": fields["sale_price"],
                "trade_allowance": fields["trade_allowance"],
                "front_gross": fields["front_gross"],
                "backend_gross": fields["backend_gross"],
                "counts_toward_units": "",
                "date_candidates": fields["date_candidates"],
                "notes": "OCR extraction; verify before import",
            },
            manual_overrides.get(pdf_path.name, {}),
        )
        for field in (
            "deal_id",
            "stock_no",
            "vin",
            "sale_date",
            "model",
            "sale_price",
            "trade_allowance",
            "front_gross",
            "backend_gross",
        ):
            if not row[field]:
                warnings.append(f"{pdf_path.name}: missing_{field}")
        if not row["counts_toward_units"]:
            warnings.append(f"{pdf_path.name}: counts_toward_units_unverified")
        rows.append(row)

    with (OUTPUT_DIR / "deals_sanitized.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    (OUTPUT_DIR / "extraction_warnings.txt").write_text(
        "\n".join(warnings),
        encoding="utf-8",
    )
    print_completeness(rows)


if __name__ == "__main__":
    main()
