import subprocess
import sys
from pathlib import Path

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import Conversation, DailyCheckin, Deal, Goal, Inventory, create_db


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEED_SCRIPT = PROJECT_ROOT / "scripts" / "seed_demo_data.py"


def test_seed_demo_data_ignores_unrelated_conversations(tmp_path):
    database_path = tmp_path / "existing-conversations.db"
    engine = create_engine(URL.create("sqlite", database=str(database_path)))
    create_db(engine)
    with Session(engine) as session, session.begin():
        session.add(Conversation(title="Existing local conversation", messages=[]))
    engine.dispose()

    result = subprocess.run(
        [
            sys.executable,
            str(SEED_SCRIPT),
            "--database-path",
            str(database_path),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=True,
        text=True,
    )
    assert "Inserted 1 monthly goal" in result.stdout
    assert "already seeded" not in result.stdout

    engine = create_engine(URL.create("sqlite", database=str(database_path)))
    try:
        with Session(engine) as session:
            assert session.query(Conversation).count() == 1
            assert session.query(Goal).count() == 1
            assert session.query(DailyCheckin).count() == 2
            assert session.query(Deal).count() == 2
            assert session.query(Inventory).count() == 3
    finally:
        engine.dispose()
