"""Storage for quick notes."""

from datetime import date
from typing import Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import Note, create_db, get_engine


def add_note(
    *,
    title: Optional[str] = None,
    body: str,
    category: str = "general",
    pinned: bool = False,
    note_date: Optional[date] = None,
    engine: Optional[Engine] = None,
) -> int:
    body = body.strip()
    if not body:
        raise ValueError("Note body is required")
    title = title.strip() or None if title is not None else None
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        row = Note(
            note_date=note_date.isoformat() if note_date else date.today().isoformat(),
            title=title.strip() or None if title else None,
            body=body,
            category=category.strip() or "general",
            pinned=1 if pinned else 0,
            archived=0,
            updated_at=None,
        )
        session.add(row)
        session.flush()
        return row.id


def list_notes(*, engine: Optional[Engine] = None) -> list[dict]:
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        rows = (
            session.query(Note)
            .filter(Note.archived == 0)
            .order_by(Note.pinned.desc(), Note.created_at.desc(), Note.id.desc())
            .all()
        )
        return [
            {
                "id": row.id,
                "note_date": row.note_date,
                "title": row.title,
                "body": row.body,
                "category": row.category,
                "pinned": bool(row.pinned),
            }
            for row in rows
        ]


def archive_note(note_id: int, *, engine: Optional[Engine] = None) -> None:
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        row = session.get(Note, note_id)
        if row is not None:
            row.archived = 1


def update_note(
    note_id: int,
    *,
    title: Optional[str] = None,
    body: str,
    category: str = "general",
    pinned: bool = False,
    note_date: Optional[date] = None,
    engine: Optional[Engine] = None,
) -> None:
    body = body.strip()
    if not body:
        raise ValueError("Note body is required")
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        row = session.get(Note, note_id)
        if row is None:
            raise ValueError("Note does not exist")
        row.title = title.strip() or None if title is not None else None
        row.body = body
        row.category = category.strip() or "general"
        row.pinned = 1 if pinned else 0
        row.note_date = note_date.isoformat() if note_date else row.note_date
        row.updated_at = date.today().isoformat()
