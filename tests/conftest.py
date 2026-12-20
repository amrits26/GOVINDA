import tempfile
from pathlib import Path

_original_get_engine = None
_temporary_database_directory = None
_isolated_engines = []


def pytest_configure(config):
    global _original_get_engine, _temporary_database_directory, _isolated_engines

    from core import db

    _original_get_engine = db.get_engine
    _isolated_engines = []
    _temporary_database_directory = tempfile.TemporaryDirectory(
        prefix="govinda-pytest-"
    )
    isolated_database_path = (
        Path(_temporary_database_directory.name) / "govinda-test.db"
    )

    def get_isolated_engine(database_path=None):
        if database_path is None:
            engine = _original_get_engine(str(isolated_database_path))
            _isolated_engines.append(engine)
            return engine
        return _original_get_engine(database_path)

    db.get_engine = get_isolated_engine


def pytest_unconfigure(config):
    global _original_get_engine, _temporary_database_directory, _isolated_engines

    if _original_get_engine is not None:
        from core import db

        db.get_engine = _original_get_engine
        _original_get_engine = None
    for engine in _isolated_engines:
        engine.dispose()
    _isolated_engines = []
    if _temporary_database_directory is not None:
        _temporary_database_directory.cleanup()
        _temporary_database_directory = None
