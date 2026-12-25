from scripts.sanitize_p_and_s import (
    apply_manual_overrides,
    classify_page,
    list_source_pdfs,
    parse_packet_text,
    print_completeness,
)


def test_parse_packet_prefers_purchase_sale_page_for_customer_fields():
    pages = [
        (1, "RTA Registration Title Application\nVIN: 1HGCM82633A004352"),
        (
            2,
            "\n".join(
                [
                    "PURCHASE AND SALE",
                    "Stock Number: ST-123",
                    "VIN: 1HGCM82633A004352",
                    "Sale Date: 12/18/2026",
                    "Model: Chevrolet Equinox",
                    "Sale Price: $43,500.00",
                    "Trade Allowance: $12,000.00",
                ]
            ),
        ),
    ]

    fields = parse_packet_text(pages)

    assert fields["vin"] == "1HGCM82633A004352"
    assert fields["stock_no"] == "ST-123"
    assert fields["sale_date"] == "2026-12-18"
    assert fields["model"] == "Equinox"
    assert fields["sale_price"] == "43500.00"
    assert fields["trade_allowance"] == "12000.00"


def test_gross_fields_only_from_visible_gross_labels():
    fields = parse_packet_text(
        [
            (1, "PURCHASE AND SALE\nVIN: 1HGCM82633A004352"),
            (2, "WE-OWE WORKSHEET\nFront Gross: $1,250.00\nBackend Gross: $800.00"),
        ]
    )

    assert fields["front_gross"] == "1250.00"
    assert fields["backend_gross"] == "800.00"


def test_unknown_and_supporting_pages_are_classified_conservatively():
    assert classify_page("Customer copy") == "unknown"
    assert classify_page("We-Owe Statement") == "supporting"


def test_nonblank_manual_values_override_ocr_but_blank_values_do_not():
    merged = apply_manual_overrides(
        {
            "deal_id": "OCR-ID",
            "sale_date": "",
            "counts_toward_units": "",
            "trade_allowance": "999.00",
            "notes": "OCR extraction",
        },
        {
            "deal_id": "MANUAL-ID",
            "sale_date": "",
            "counts_toward_units": "0",
            "trade_allowance": "",
            "notes": "",
        },
    )

    assert merged == {
        "deal_id": "MANUAL-ID",
        "sale_date": "",
        "counts_toward_units": "0",
        "trade_allowance": "",
        "notes": "",
    }


def test_completeness_report_contains_only_field_counts(capsys):
    print_completeness(
        [
            {"vin": "not-for-output", "model": ""},
            {"vin": "", "model": "not-for-output", "backend_gross": ""},
        ]
    )

    output = capsys.readouterr().out
    assert "vin: OK=1 BLANK=1" in output
    assert "model: OK=1 BLANK=1" in output
    assert "backend_gross: OK=0 BLANK=2" in output
    assert "not-for-output" not in output


def test_source_pdf_listing_includes_arbitrary_packet_names(tmp_path):
    (tmp_path / "#9.pdf").touch()
    (tmp_path / "ford.pdf").touch()
    (tmp_path / "ignore.txt").touch()

    assert [path.name for path in list_source_pdfs(tmp_path)] == ["#9.pdf", "ford.pdf"]
