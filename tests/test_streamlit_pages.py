from concurrent.futures import Future
from pathlib import Path

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]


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
    assert len(app.get("progress")) == 1
