from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import Memory, create_db
from core.memory import (
    delete_memory,
    list_memories,
    remember_fact,
    save_memory,
    search_memories,
    update_memory,
)


def test_remember_fact_only_proposes_and_does_not_save(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "memory.db")))
    create_db(engine)

    proposal = remember_fact("My manager is Dave", "personal")

    assert proposal["status"] == "confirmation_required"
    with Session(engine) as session:
        assert session.query(Memory).count() == 0
    engine.dispose()


def test_approved_memory_can_be_searched_updated_and_deleted(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "memory.db")))
    create_db(engine)

    saved = save_memory(
        "My manager is Dave",
        "personal",
        engine=engine,
    )
    assert saved["approved"] is True
    assert search_memories("manager Dave", engine=engine)[0]["id"] == saved["id"]
    assert search_memories("manager Dave", engine=engine)[0]["source"] == "user_defined"
    assert list_memories(engine=engine)[0]["content"] == "My manager is Dave"

    updated = update_memory(saved["id"], "My manager is Dana", "work", engine=engine)
    assert updated["category"] == "work"
    assert search_memories("Dana", engine=engine)[0]["id"] == saved["id"]

    delete_memory(saved["id"], engine=engine)
    assert list_memories(engine=engine) == []
    engine.dispose()
