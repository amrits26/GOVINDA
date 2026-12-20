import pytest
import speech_recognition as sr

from core.voice import synthesize_speech, transcribe_audio


def test_transcribe_audio_uses_google_and_returns_recognized_text(monkeypatch):
    class FakeAudioFile:
        def __init__(self, file_object):
            assert file_object.read() == b"wav bytes"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeRecognizer:
        def record(self, audio_file):
            return "recorded audio"

        def recognize_google(self, recording):
            assert recording == "recorded audio"
            return "  Check my latest deal  "

    monkeypatch.setattr(sr, "AudioFile", FakeAudioFile)
    monkeypatch.setattr(sr, "Recognizer", FakeRecognizer)

    assert transcribe_audio(b"wav bytes") == "Check my latest deal"


def test_transcribe_audio_logs_and_wraps_recognition_failure(monkeypatch, caplog):
    class FakeAudioFile:
        def __init__(self, _file_object):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeRecognizer:
        def record(self, _audio_file):
            return "recorded audio"

        def recognize_google(self, _recording):
            raise RuntimeError("mock recognition provider failure")

    monkeypatch.setattr(sr, "AudioFile", FakeAudioFile)
    monkeypatch.setattr(sr, "Recognizer", FakeRecognizer)

    with pytest.raises(RuntimeError, match="Speech recognition failed.*retry"):
        transcribe_audio(b"wav bytes")

    assert "mock recognition provider failure" in caplog.text
    assert "Google speech recognition" in caplog.text


def test_synthesize_speech_returns_local_audio_and_cleans_temp_file(monkeypatch):
    import comtypes
    import pyttsx3

    class FakeEngine:
        output_path = None

        def save_to_file(self, text, path):
            assert text == "Hello from GOVINDA."
            type(self).output_path = path
            with open(path, "wb") as audio_file:
                audio_file.write(b"wav bytes")

        def runAndWait(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(comtypes, "CoInitialize", lambda: None)
    monkeypatch.setattr(comtypes, "CoUninitialize", lambda: None)
    monkeypatch.setattr(pyttsx3, "init", lambda: FakeEngine())

    assert synthesize_speech("Hello from GOVINDA.") == b"wav bytes"
    assert not __import__("os").path.exists(FakeEngine.output_path)
