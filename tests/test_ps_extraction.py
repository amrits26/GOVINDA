from scripts.sanitize_p_and_s import classify_page, parse_packet_text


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
