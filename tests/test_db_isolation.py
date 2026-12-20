from pathlib import Path

from core.db import get_engine


def test_default_database_engine_uses_pytest_isolated_database():
    real_database_path = Path(__file__).resolve().parents[1] / "data" / "govinda.db"
    engine = get_engine()
    try:
        assert Path(engine.url.database).resolve() != real_database_path.resolve()
        assert "govinda-pytest-" in engine.url.database
    finally:
        engine.dispose()
