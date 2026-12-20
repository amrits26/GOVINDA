"""Local speech synthesis and Google-backed speech recognition helpers."""

import logging
import os
import tempfile
import warnings
from io import BytesIO


logger = logging.getLogger(__name__)


def transcribe_audio(audio_bytes: bytes) -> str:
    """Transcribe WAV audio captured by Streamlit's audio_input widget."""
    if not audio_bytes:
        raise ValueError("The voice recording is empty.")
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r"aifc was removed in Python 3\.13\..*",
                category=DeprecationWarning,
                module=r"speech_recognition",
            )
            import speech_recognition as sr
    except ImportError as error:
        raise RuntimeError(
            "SpeechRecognition is unavailable. Install the project requirements."
        ) from error

    recognizer = sr.Recognizer()
    try:
        with sr.AudioFile(BytesIO(audio_bytes)) as audio_file:
            recording = recognizer.record(audio_file)
        transcription = recognizer.recognize_google(recording).strip()
    except sr.UnknownValueError as error:
        logger.exception("Google speech recognition could not understand audio")
        raise ValueError("GOVINDA could not understand that recording. Please try again.") from error
    except sr.RequestError as error:
        logger.exception("Google speech-recognition request failed")
        raise RuntimeError(
            "Speech recognition failed. Check your internet connection and retry."
        ) from error
    except Exception as error:
        logger.exception("Unexpected error during Google speech recognition")
        raise RuntimeError(
            "Speech recognition failed. Check your connection and retry."
        ) from error
    if not transcription:
        raise ValueError("No speech was detected. Please try another recording.")
    return transcription


def synthesize_speech(text: str) -> bytes:
    """Create a WAV response using local pyttsx3 speech synthesis."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("There is no response text to speak.")
    try:
        import pyttsx3
    except ImportError as error:
        raise RuntimeError(
            "pyttsx3 is unavailable. Install the project requirements."
        ) from error

    com_initialized = False
    if os.name == "nt":
        import comtypes

        comtypes.CoInitialize()
        com_initialized = True

    audio_path = None
    engine = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as audio_file:
            audio_path = audio_file.name
        engine = pyttsx3.init()
        engine.save_to_file(text.strip(), audio_path)
        engine.runAndWait()
        with open(audio_path, "rb") as audio_file:
            audio_bytes = audio_file.read()
        if not audio_bytes:
            raise RuntimeError("Local speech synthesis returned an empty audio file.")
        return audio_bytes
    finally:
        if engine is not None:
            engine.stop()
        if audio_path is not None and os.path.exists(audio_path):
            os.remove(audio_path)
        if com_initialized:
            import comtypes

            comtypes.CoUninitialize()
