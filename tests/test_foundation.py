from sqlalchemy import URL, create_engine, inspect

from core.config import load_config
from core.db import create_db, get_engine


def test_database_creates_all_required_tables(tmp_path):
    database_path = str(tmp_path / "govinda-test.db")
    engine = create_engine(URL.create("sqlite", database=database_path))

    create_db(engine)

    inspector = inspect(engine)
    expected_columns = {
        "deals": {
            "deal_date", "stock_number", "customer_id", "year", "make", "model", "trim",
            "sale_price", "cost", "pack", "holdback", "trade_allowance", "trade_acv",
            "front_gross", "back_gross", "total_gross", "deal_type", "notes",
        },
        "pay_components": {"deal_id", "component_name", "amount", "pay_period"},
        "onstar_records": {
            "deal_id", "customer_id", "activation_date", "subscription_tier",
            "commission_amount", "trial_end_date", "notes",
        },
        "documents": {"filename", "file_path", "doc_type", "deal_id", "parsed", "raw_text", "notes"},
        "followups": {"customer_id", "deal_id", "due_date", "reason", "completed"},
        "conversations": {"title", "messages"},
        "memories": {"category", "content", "source", "approved"},
        "knowledge_documents": {"filename", "file_path", "content_hash", "chunk_count"},
        "knowledge_chunks": {"document_id", "chunk_index", "content", "embedding"},
    }
    assert set(expected_columns).issubset(set(inspector.get_table_names()))
    for table_name, expected in expected_columns.items():
        column_names = {column["name"] for column in inspector.get_columns(table_name)}
        assert column_names == expected | {"id", "created_at", "updated_at"}


def test_engine_uses_supplied_sqlite_path(tmp_path):
    database_path = str(tmp_path / "custom.db")

    engine = get_engine(database_path)

    assert engine.url.database == database_path
    engine.dispose()


def test_config_loader_reads_supplied_pay_plan():
    assert load_config() == {
        "pay_plan": {
            "flat_per_unit": 200,
            "front_end_commission_pct": 0.05,
            "mini_deal_flat": 100,
            "mini_threshold": 500,
            "flat_stacks_on_mini": False,
            "volume_bonus_tiers": [
                {"units": 10, "bonus": 500},
                {"units": 15, "bonus": 1000},
                {"units": 20, "bonus": 2000},
            ],
            "back_end_spiff_pct": 0.03,
            "csi_bonus": 300,
            "onstar_activation_bonus": 25,
            "onstar_retention_bonus": 50,
            "pack_default": 500,
            "holdback_pct_of_invoice": 0.03,
        },
        "assistant": {"model": "gemini-2.5-flash"},
    }