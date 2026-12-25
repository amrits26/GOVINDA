from concurrent.futures import Future
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import streamlit
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

import core.assistant as assistant
import core.db as database
from core.deal_storage import save_deal_entry
from core.goals import create_goal
import core.inventory as inventory
import core.voice as voice


ROOT = Path(__file__).resolve().parents[1]
PAGES_DIRECTORY = ROOT / "ui_streamlit" / "pages"


def test_every_streamlit_page_renders_without_exceptions():
    page_paths = sorted(PAGES_DIRECTORY.glob("*.py"))
    expected_pages = {
        "0_Home.py",
        "1_Deal_Entry.py",
        "2_Sales_Log.py",
        "3_Ask_Govinda.py",
        "4_Upload_Deals.py",
        "5_Memory.py",
        "6_Knowledge.py",
        "7_Reconciliation.py",
        "8_Goals.py",
        "9_Coaching.py",
        "10_Inventory.py",
        "11_System_Health.py",
    }

    assert expected_pages.issubset({path.name for path in page_paths})
    for page_path in page_paths:
        app = AppTest.from_file(str(page_path), default_timeout=30).run()
        assert not app.exception, f"{page_path.name} raised: {app.exception}"


def test_sales_log_page_renders_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "2_Sales_Log.py"),
        default_timeout=30,
    ).run()
    assert not app.exception
    assert any(metric.label == "Total Units" for metric in app.metric)
    assert any(button.label == "Download as CSV" for button in app.get("download_button"))


def test_upload_page_renders_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "4_Upload_Deals.py"),
        default_timeout=30,
    )
    app.session_state["deal_document_fields"] = {
        "stock_number": "S-201",
        "year": 2026,
        "model": "Equinox",
        "sale_price": 45000.0,
        "cost": 42000.0,
        "trade_allowance": 0.0,
        "trade_acv": 0.0,
        "back_gross": 1500.0,
    }
    app.run()

    assert not app.exception
    assert any(uploader.label == "Choose a deal document" for uploader in app.get("file_uploader"))
    assert any(field.label == "Stock Number" for field in app.text_input)
    assert any(field.label == "Sale Price" for field in app.number_input)


def test_deal_entry_saves_with_only_date_stock_and_confirmation(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "deal-entry.db")))
    database.create_db(engine)
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    streamlit.cache_resource.clear()

    app = AppTest.from_file(
        str(PAGES_DIRECTORY / "1_Deal_Entry.py"),
        default_timeout=30,
    ).run()
    next(field for field in app.date_input if field.label == "Deal date").set_value(
        date(2026, 12, 25)
    )
    next(field for field in app.text_input if field.label == "Stock number").set_value(
        "49831"
    )
    next(
        item
        for item in app.checkbox
        if item.label == "I reviewed this deal and confirm it may be saved"
    ).set_value(True)
    next(item for item in app.button if item.label == "Save deal").click().run()

    assert not app.exception
    with Session(engine) as session:
        saved = session.query(database.Deal).filter_by(stock_number="49831").one()
    assert saved.deal_date is not None
    assert saved.sale_price is None
    assert saved.cost is None
    assert saved.back_gross is None
    assert saved.total_gross is None
    engine.dispose()
    streamlit.cache_resource.clear()


def test_deal_entry_preview_missing_gross_is_unverified_and_invalid_text_errors(
    tmp_path, monkeypatch
):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "preview.db")))
    database.create_db(engine)
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    streamlit.cache_resource.clear()

    app = AppTest.from_file(
        str(PAGES_DIRECTORY / "1_Deal_Entry.py"),
        default_timeout=30,
    ).run()
    next(item for item in app.button if item.label == "Preview calculations").click().run()
    assert not app.exception
    assert any("UNVERIFIED" in warning.value for warning in app.warning)

    next(field for field in app.text_input if field.label == "Sale price (optional)").set_value(
        "not-a-number"
    )
    next(item for item in app.button if item.label == "Preview calculations").click().run()
    assert not app.exception
    assert any("Sale price must be a valid number" in error.value for error in app.error)
    engine.dispose()
    streamlit.cache_resource.clear()


def test_incomplete_deal_renders_safely_in_downstream_pages(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "downstream.db")))
    database.create_db(engine)
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    today = date.today()
    save_deal_entry(
        engine,
        deal_date=today,
        stock_number="INCOMPLETE",
    )
    create_goal(
        "daily",
        target_units=1,
        target_gross=500,
        target_pay=100,
        start_date=today,
        end_date=today,
        engine=engine,
    )

    downstream_pages = (
        "0_Home.py",
        "2_Sales_Log.py",
        "7_Reconciliation.py",
        "8_Goals.py",
        "9_Coaching.py",
    )
    for page_name in downstream_pages:
        streamlit.cache_resource.clear()
        app = AppTest.from_file(
            str(PAGES_DIRECTORY / page_name),
            default_timeout=30,
        ).run()
        if page_name == "7_Reconciliation.py":
            next(button for button in app.button if button.label == "Reconcile week").click().run()
            assert any(
                metric.label == "Calculated" and metric.value == "UNVERIFIED"
                for metric in app.metric
            )
        if page_name == "2_Sales_Log.py":
            assert any(
                metric.label == "Total Gross" and metric.value == "UNVERIFIED"
                for metric in app.metric
            )
        if page_name == "8_Goals.py":
            assert any("partially unverified" in warning.value for warning in app.warning)
        assert not app.exception, f"{page_name} raised: {app.exception}"

    engine.dispose()
    streamlit.cache_resource.clear()


def test_memory_page_renders_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "5_Memory.py"),
        default_timeout=30,
    ).run()

    assert not app.exception
    assert any(button.label == "Save Memory" for button in app.button)


def test_knowledge_page_renders_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "6_Knowledge.py"),
        default_timeout=30,
    ).run()

    assert not app.exception
    assert any(
        uploader.label == "Upload a knowledge document"
        for uploader in app.get("file_uploader")
    )


def test_reconciliation_page_renders_results_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "7_Reconciliation.py"),
        default_timeout=30,
    ).run()
    app.button[0].click().run()

    assert not app.exception
    assert {metric.label for metric in app.metric}.issuperset(
        {"Calculated", "Actual", "Variance (actual - calculated)"}
    )
    assert any(button.label == "Save Reconciliation" for button in app.button)


def test_goals_page_renders_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "8_Goals.py"),
        default_timeout=30,
    ).run()

    assert not app.exception
    assert any(button.label == "Create Goal" for button in app.button)
    assert any(item.label == "Goal horizon" for item in app.selectbox)


def test_coaching_page_renders_checkin_and_trend_table():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "9_Coaching.py"),
        default_timeout=30,
    ).run()

    assert not app.exception
    assert any(button.label == "Save Today's Check-In" for button in app.button)
    assert any(button.label == "Talk to GOVINDA about my week" for button in app.button)
    assert {field.label for field in app.number_input}.issuperset(
        {"Contacts", "Appointments set", "Demos", "Write-ups", "Deals closed"}
    )


def test_inventory_page_renders_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "10_Inventory.py"),
        default_timeout=30,
    ).run()

    assert not app.exception
    assert any(
        item.label == "Upload a DMS or website-admin CSV export"
        for item in app.get("file_uploader")
    )
    assert any(button.label == "Try Web Fetch" for button in app.button)
    assert any(metric.label == "Stale inventory (last seen over 7 days ago)" for metric in app.metric)


def test_ask_govinda_page_renders_coaching_insight_approval():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "3_Ask_Govinda.py"),
        default_timeout=30,
    )
    app.session_state["pending_actions"] = [
        {
            "tool_name": "save_coaching_insight",
            "arguments": {
                "category": "skill",
                "content": "Ask for the next step after a demo.",
            },
            "draft": {
                "status": "confirmation_required",
                "category": "skill",
                "content": "Ask for the next step after a demo.",
            },
        }
    ]
    app.run()

    assert not app.exception
    assert any(
        item.label == "I approve saving this coaching insight"
        for item in app.checkbox
    )
    assert any(button.label == "Save Coaching Insight" for button in app.button)


def test_ask_govinda_displays_gemini_failure_as_error(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "run_govinda_agent",
        lambda *_args: {
            "response": "Gemini request failed. Retry.",
            "error": "Gemini request failed. Retry.",
            "tools_used": [],
            "pending_actions": [],
        },
    )
    app = AppTest.from_file(
        str(PAGES_DIRECTORY / "3_Ask_Govinda.py"),
        default_timeout=30,
    ).run()
    app.chat_input[0].set_value("Hello GOVINDA").run()

    assert not app.exception
    assert any("Gemini request failed. Retry." in error.value for error in app.error)


def test_ask_govinda_displays_tool_failures_as_errors(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "run_govinda_agent",
        lambda *_args: {
            "response": "The lookup did not complete.",
            "tools_used": ["get_vehicle_recalls"],
            "tool_errors": ["NHTSA is temporarily unavailable. Retry."],
            "pending_actions": [],
        },
    )
    app = AppTest.from_file(
        str(PAGES_DIRECTORY / "3_Ask_Govinda.py"),
        default_timeout=30,
    ).run()
    app.chat_input[0].set_value("Check recalls").run()

    assert not app.exception
    assert any("NHTSA is temporarily unavailable" in error.value for error in app.error)


def test_ask_govinda_displays_speech_recognition_failure_as_error(monkeypatch):
    class FakeAudioRecording:
        def getvalue(self):
            return b"fake wav bytes"

    def failed_transcription(_audio_bytes):
        raise RuntimeError("Speech recognition failed. Check your connection and retry.")

    monkeypatch.setattr(
        streamlit,
        "audio_input",
        lambda *_args, **_kwargs: FakeAudioRecording(),
    )
    monkeypatch.setattr(voice, "transcribe_audio", failed_transcription)
    app = AppTest.from_file(
        str(PAGES_DIRECTORY / "3_Ask_Govinda.py"),
        default_timeout=30,
    ).run()

    assert not app.exception
    assert any("Speech recognition failed" in error.value for error in app.error)
    assert any("retry" in error.value.lower() for error in app.error)


def test_inventory_displays_public_fetch_failure_as_error(monkeypatch):
    def failed_fetch():
        raise TimeoutError("mock recommendation timeout")

    monkeypatch.setattr(inventory, "fetch_recommendations", failed_fetch)
    app = AppTest.from_file(
        str(PAGES_DIRECTORY / "10_Inventory.py"),
        default_timeout=30,
    ).run()
    next(button for button in app.button if button.label == "Try Web Fetch").click().run()

    assert not app.exception
    assert any("Public recommendations could not be loaded" in error.value for error in app.error)
    assert any("retry" in error.value.lower() for error in app.error)


def test_coaching_request_is_prefilled_until_user_sends(monkeypatch):
    sent_prompts = []
    monkeypatch.setattr(
        assistant,
        "run_govinda_agent",
        lambda prompt, history: sent_prompts.append(prompt)
        or {"response": "Let's review your week.", "tools_used": [], "pending_actions": []},
    )
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "3_Ask_Govinda.py"),
        default_timeout=30,
    )
    app.session_state["pending_coaching_prompt"] = "Coach me on my week."
    app.run()

    assert not app.exception
    assert sent_prompts == []
    assert app.text_area[0].value == "Coach me on my week."

    app.button[0].click().run()

    assert not app.exception
    assert sent_prompts == ["Coach me on my week."]


def test_ask_govinda_page_renders_memory_confirmation_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "3_Ask_Govinda.py"),
        default_timeout=30,
    )
    app.session_state["pending_actions"] = [
        {
            "tool_name": "remember_fact",
            "arguments": {
                "content": "My manager is Dave",
                "category": "personal",
            },
            "draft": {
                "content": "My manager is Dave",
                "category": "personal",
                "source": "user_defined",
                "status": "confirmation_required",
            },
        }
    ]
    app.run()

    assert not app.exception
    assert any(item.label == "I approve saving this memory" for item in app.checkbox)


def test_ask_govinda_renders_audio_input_and_output_without_exceptions():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "3_Ask_Govinda.py"),
        default_timeout=30,
    )
    audio_future = Future()
    audio_future.set_result(b"test wav audio")
    app.session_state["voice_output_enabled"] = True
    app.session_state["voice_output_future"] = audio_future
    app.run()

    assert not app.exception
    assert any(
        widget.label == "Record a message"
        for widget in app.get("audio_input")
    )
    assert app.get("audio")
    app.run()
    assert not app.exception
    assert app.get("audio")


def test_dashboard_app_renders_without_exceptions():
    app = AppTest.from_file(str(ROOT / "ui_streamlit" / "app.py"), default_timeout=30).run()

    assert not app.exception
    assert {metric.label for metric in app.metric}.issuperset(
        {"MTD units", "MTD total gross", "MTD pay"}
    )
    assert len(app.get("progress")) >= 1


def test_home_sections_and_navigation_chips_render():
    app = AppTest.from_file(
        str(ROOT / "ui_streamlit" / "pages" / "0_Home.py"),
        default_timeout=30,
    ).run()

    assert not app.exception
    assert any("December Imperial" in metric.label for metric in app.metric)
    assert any("Pending Deals" in heading.value for heading in app.subheader)
