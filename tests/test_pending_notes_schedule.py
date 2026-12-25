from datetime import date

import pytest
from sqlalchemy import text

from core.db import create_db, get_engine
from core.notes import add_note, archive_note, list_notes, update_note
from core.pending import (
    add_pending_deal,
    archive_pending_deal,
    list_pending_deals,
    update_pending_deal,
)
from core.schedule import (
    add_schedule_override,
    get_schedule_for_date,
    seed_schedule,
)


def test_pending_deal_validation_and_archive(tmp_path):
    engine = get_engine(str(tmp_path / "test.db"))
    create_db(engine)

    deal_id = add_pending_deal(
        stock_no="S-100",
        vin="VIN-100",
        model="Tahoe",
        stage="ordered",
        engine=engine,
    )
    assert len(list_pending_deals(engine=engine)) == 1
    update_pending_deal(
        deal_id,
        stock_no="S-101",
        model="Silverado",
        stage="financing",
        engine=engine,
    )
    updated = list_pending_deals(engine=engine)[0]
    assert updated["stage"] == "financing"
    assert updated["model"] == "Silverado"
    archive_pending_deal(deal_id, engine=engine)
    assert list_pending_deals(engine=engine) == []

    with pytest.raises(ValueError):
        add_pending_deal(stage="invalid", engine=engine)


def test_notes_require_body_and_archive(tmp_path):
    engine = get_engine(str(tmp_path / "test.db"))
    create_db(engine)

    with pytest.raises(ValueError):
        add_note(body="  ", engine=engine)
    note_id = add_note(title="Follow-up", body="Call dealer", pinned=True, engine=engine)
    assert len(list_notes(engine=engine)) == 1
    update_note(note_id, title="Updated", body="Call dealer tomorrow", pinned=False, engine=engine)
    updated = list_notes(engine=engine)[0]
    assert updated["title"] == "Updated"
    assert updated["pinned"] is False
    archive_note(note_id, engine=engine)
    assert list_notes(engine=engine) == []


def test_schedule_seed_friday_sundays_and_override(tmp_path):
    engine = get_engine(str(tmp_path / "test.db"))
    create_db(engine)
    seed_schedule(engine)

    friday = get_schedule_for_date(date(2026, 12, 25), engine=engine)
    assert friday["status"] == "working"
    assert friday["source"] == "override"

    anchor = get_schedule_for_date(date(2026, 12, 27), engine=engine)
    assert anchor["status"] == "working"
    assert anchor["source"] == "override"

    assert get_schedule_for_date(date(2027, 1, 3), engine=engine)["status"] == "off"
    assert get_schedule_for_date(date(2027, 1, 10), engine=engine)["status"] == "working"
    assert get_schedule_for_date(date(2026, 12, 13), engine=engine)["status"] == "working"
    assert get_schedule_for_date(date(2027, 1, 17), engine=engine)["status"] == "off"
    assert get_schedule_for_date(date(2027, 1, 24), engine=engine)["status"] == "working"

    add_schedule_override(
        date(2027, 1, 10),
        is_off=False,
        start_time="10:00",
        end_time="14:00",
        reason="test override",
        engine=engine,
    )
    override = get_schedule_for_date(date(2027, 1, 10), engine=engine)
    assert override["status"] == "working"
    assert override["reason"] == "test override"
