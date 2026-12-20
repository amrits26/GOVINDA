from decimal import Decimal

import pytest
from sqlalchemy import URL, create_engine

import core.inventory as inventory
from core.db import Inventory, create_db


def test_import_inventory_csv_and_search_by_model_and_price(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "inventory.db")))
    create_db(engine)
    csv_path = tmp_path / "vehicles.csv"
    csv_path.write_text(
        "Stock Number,VIN,Year,Make,Model,Trim,Condition,Price,Mileage,Color\n"
        'C-101,1G1TEST000000001,2025,Chevrolet,Equinox,LT,New,"$29,995",10,White\n'
        "C-102,1G1TEST000000002,2023,Chevrolet,Equinox,RS,Used,24900,18000,Black\n"
        "T-201,1G1TEST000000003,2024,Chevrolet,Trax,LS,Used,22000,12000,Blue\n",
        encoding="utf-8",
    )

    result = inventory.import_inventory_csv(str(csv_path), engine=engine)
    matches = inventory.search_inventory(
        model="equi",
        max_price=25_000,
        engine=engine,
    )

    assert result == {"imported": 3, "updated": 0, "skipped": 0, "errors": []}
    assert len(matches) == 1
    assert matches[0]["stock_number"] == "C-102"
    assert matches[0]["price"] == Decimal("24900.00")
    engine.dispose()


def test_reimport_updates_stock_number_and_refreshes_last_seen(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "updates.db")))
    create_db(engine)
    csv_path = tmp_path / "vehicles.csv"
    csv_path.write_text(
        "stock_number,model,price\nC-101,Equinox,25000\n",
        encoding="utf-8",
    )
    first = inventory.import_inventory_csv(str(csv_path), engine=engine)
    csv_path.write_text(
        "stock number,model,price\nc-101,Equinox,24000\n",
        encoding="utf-8",
    )

    second = inventory.import_inventory_csv(str(csv_path), engine=engine)
    matches = inventory.search_inventory(engine=engine)

    assert first["imported"] == 1
    assert second["updated"] == 1
    assert len(matches) == 1
    assert matches[0]["stock_number"] == "C-101"
    assert matches[0]["price"] == Decimal("24000.00")
    engine.dispose()


def test_import_normalizes_alias_headers_and_messy_vehicle_values(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "aliases.db")))
    create_db(engine)
    csv_path = tmp_path / "vehicles.csv"
    csv_path.write_text(
        "Unit Number,Vehicle Identification Number,Vehicle Year,Manufacturer,"
        "Vehicle Name,Grade,Asking Price,Odometer Reading\n"
        '" c-901 "," 1g1zb5st7hf123456 "," 2025 "," Chevrolet ",'
        '" Equinox   LT "," LT ","$29,995","18,200"\n',
        encoding="utf-8",
    )

    result = inventory.import_inventory_csv(str(csv_path), engine=engine)
    matches = inventory.search_inventory(
        make="chevrolet",
        model="equinox",
        max_price=30000,
        engine=engine,
    )

    assert result == {"imported": 1, "updated": 0, "skipped": 0, "errors": []}
    assert len(matches) == 1
    assert matches[0]["stock_number"] == "C-901"
    assert matches[0]["vin"] == "1G1ZB5ST7HF123456"
    assert matches[0]["year"] == 2025
    assert matches[0]["model"] == "Equinox LT"
    assert matches[0]["trim"] == "LT"
    assert matches[0]["price"] == Decimal("29995.00")
    assert matches[0]["mileage"] == 18200
    engine.dispose()


def test_import_ignores_invalid_vin_but_keeps_vehicle_row(tmp_path, caplog):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "invalid-vin.db")))
    create_db(engine)
    csv_path = tmp_path / "vehicles.csv"
    csv_path.write_text(
        "stock_number,vin,year,make,model,price\n"
        "C-902,1G1TEST00000000I1,2024,Chevrolet,Trax,22000\n",
        encoding="utf-8",
    )

    result = inventory.import_inventory_csv(str(csv_path), engine=engine)
    matches = inventory.search_inventory(engine=engine)

    assert result["imported"] == 1
    assert result["skipped"] == 0
    assert result["errors"] == []
    assert "Ignoring invalid inventory VIN on row 2" in caplog.text
    assert matches[0]["vin"] is None
    engine.dispose()


def test_fetch_recommendations_logs_and_reraises_request_failure(monkeypatch, caplog):
    request_options = {}

    def failed_urlopen(request, timeout):
        request_options["url"] = request.full_url
        request_options["timeout"] = timeout
        raise TimeoutError("public endpoint timed out")

    monkeypatch.setattr(inventory, "urlopen", failed_urlopen)

    with pytest.raises(TimeoutError, match="public endpoint timed out"):
        inventory.fetch_recommendations()

    assert request_options == {
        "url": inventory.RECOMMENDATIONS_URL,
        "timeout": 5,
    }
    assert "Public inventory recommendation fetch failed" in caplog.text
    assert "public endpoint timed out" in caplog.text


def test_fetch_recommendations_normalizes_recognized_json(monkeypatch):
    class MockResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"vehicles":[{"stockNumber":"C-101","make":"Chevrolet","model":"Equinox","price":25000}]}'

    monkeypatch.setattr(inventory, "urlopen", lambda *_args, **_kwargs: MockResponse())

    results = inventory.fetch_recommendations()

    assert results == [
        {
            "stock_number": "C-101",
            "make": "Chevrolet",
            "model": "Equinox",
            "price": Decimal("25000"),
            "source": "web",
        }
    ]
