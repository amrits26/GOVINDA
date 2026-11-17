"""Approval-gated persistent memories for GOVINDA."""

import re
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import Memory, create_db, get_engine


MEMORY_SOURCES = {"user_defined", "inferred"}


def _validated_text(value: str, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must not be empty.")
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(f"{field} must be no more than {max_length} characters.")
    return value


def remember_fact(
    content: str,
    category: str = "personal",
    source: str = "user_defined",
) -> dict:
    """Return a proposal only; saving always requires a separate explicit approval."""
    content = _validated_text(content, "Memory content", 4000)
    category = _validated_text(category, "Memory category", 100)
    if source not in MEMORY_SOURCES:
        raise ValueError("Memory source must be 'user_defined' or 'inferred'.")
    return {
        "status": "confirmation_required",
        "content": content,
        "category": category,
        "source": source,
        "message": "Memory proposed but not saved. Ask the user whether it should be saved.",
    }


def save_memory(
    content: str,
    category: str = "personal",
    source: str = "user_defined",
    *,
    engine: Optional[Engine] = None,
) -> dict:
    """Persist a memory after the caller has collected explicit user approval."""
    proposal = remember_fact(content, category, source)
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        memory = Memory(
            content=proposal["content"],
            category=proposal["category"],
            source=proposal["source"],
            approved=True,
        )
        session.add(memory)
        session.flush()
        return memory_to_dict(memory)


def memory_to_dict(memory: Memory) -> dict:
    return {
        "id": memory.id,
        "category": memory.category,
        "content": memory.content,
        "source": memory.source,
        "created_at": memory.created_at.isoformat() if memory.created_at else None,
        "approved": memory.approved,
    }


def list_memories(*, engine: Optional[Engine] = None) -> list:
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        memories = (
            session.query(Memory)
            .filter(Memory.approved.is_(True))
            .order_by(Memory.created_at.desc(), Memory.id.desc())
            .all()
        )
        return [memory_to_dict(memory) for memory in memories]


def search_memories(query: str, *, engine: Optional[Engine] = None) -> list:
    """Search approved memories using case-insensitive keyword overlap."""
    if not isinstance(query, str) or not query.strip():
        return []
    terms = set(re.findall(r"\w+", query.casefold()))
    if not terms:
        return []
    matches = []
    for memory in list_memories(engine=engine):
        memory_terms = set(
            re.findall(
                r"\w+",
                f"{memory['category']} {memory['content']}".casefold(),
            )
        )
        overlap = terms & memory_terms
        if overlap:
            matches.append({**memory, "matches": len(overlap)})
    return sorted(matches, key=lambda item: (-item["matches"], -item["id"]))


def update_memory(
    memory_id: int,
    content: str,
    category: str,
    *,
    engine: Optional[Engine] = None,
) -> dict:
    content = _validated_text(content, "Memory content", 4000)
    category = _validated_text(category, "Memory category", 100)
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        memory = session.get(Memory, memory_id)
        if memory is None or not memory.approved:
            raise ValueError("Approved memory was not found.")
        memory.content = content
        memory.category = category
        session.flush()
        return memory_to_dict(memory)


def delete_memory(memory_id: int, *, engine: Optional[Engine] = None) -> None:
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        memory = session.get(Memory, memory_id)
        if memory is not None:
            session.delete(memory)
