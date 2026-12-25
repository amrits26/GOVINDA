from unittest.mock import MagicMock

from core.document_parser import (
    DEAL_FIELDS,
    extract_image_text,
    extract_pdf_text,
    parse_deal_fields,
)


def test_parse_deal_fields_extracts_labeled_values_and_leaves_missing_blank():
    fields = parse_deal_fields(
        "\n".join(
            [
                "Stock Number: S-201",
                "Model Year: 2026",
                "Model: Chevrolet Equinox",
                "Sale Price: $45,000.00",
                "Cost: $42,000",
                "Trade Allowance: $10,000",
                "Trade ACV: $8,000",
                "Back Gross: $1,500",
            ]
        )
    )

    assert tuple(fields) == DEAL_FIELDS
    assert fields == {
        "sale_date": None,
        "stock_number": "S-201",
        "year": 2026,
        "model": "Equinox",
        "sale_price": 45000.0,
        "cost": 42000.0,
        "trade_allowance": 10000.0,
        "trade_acv": 8000.0,
        "back_gross": 1500.0,
    }


def test_pdf_extraction_combines_text_from_all_pages(monkeypatch):
    first_page = MagicMock()
    first_page.extract_text.return_value = "Stock Number: S-1"
    second_page = MagicMock()
    second_page.extract_text.return_value = "Model: Trax"
    pdf = MagicMock()
    pdf.__enter__.return_value.pages = [first_page, second_page]
    monkeypatch.setattr("core.document_parser.pdfplumber.open", lambda _: pdf)

    assert extract_pdf_text(b"pdf bytes") == "Stock Number: S-1\nModel: Trax"


def test_image_extraction_uses_the_local_ocr_engine():
    ocr_engine = MagicMock(return_value=([([[0, 0]], "Model: Blazer", 0.99)], 0.01))

    assert extract_image_text(b"image bytes", ocr_engine) == "Model: Blazer"
    ocr_engine.assert_called_once_with(b"image bytes")


def test_unlabeled_fields_remain_empty():
    assert parse_deal_fields("No recognizable deal data") == {
        "sale_date": None,
        "stock_number": "",
        "year": None,
        "model": "",
        "sale_price": None,
        "cost": None,
        "trade_allowance": None,
        "trade_acv": None,
        "back_gross": None,
    }


def test_sale_date_is_extracted_when_labeled():
    fields = parse_deal_fields("Sale Date: 12/25/2026")
    assert fields["sale_date"].isoformat() == "2026-12-25"
