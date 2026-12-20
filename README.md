# GOVINDA

A local, single-user Streamlit assistant for dealership sales workflows, with deterministic calculations and Gemini chat.

Jarvis but for me.

GOVINDA is a local, single-user Streamlit assistant for dealership sales work. It combines voice input, a conversational chat agent, local document retrieval, approval-gated memory, and deterministic gross/pay and customer finance calculations. The UI presents drafts and requests confirmation before saving deals or memories.

## Quickstart (PowerShell)

1. Clone the repository:

   ```powershell
   git clone https://github.com/amrits26/GOVINDA.git
   Set-Location GOVINDA
   ```

2. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install the project dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Create `.env` in the repository root and add your key:

   ```text
   GEMINI_API_KEY=your-key-here
   ```

   Replace the placeholder with your own key. Do not commit `.env`.

5. Run GOVINDA from the repository root:

   ```powershell
   python -m streamlit run ui_streamlit/app.py
   ```

## Architecture

- **Voice:** Streamlit captures audio; SpeechRecognition sends recordings to Google's speech-recognition service for transcription. Optional spoken responses are generated locally with `pyttsx3`.
- **Chat Agent:** `core/assistant.py` calls Gemini through its OpenAI-compatible API and runs a bounded tool-calling loop. Only the allowlisted tools in `core/tools.py` can be called; the model does not calculate compensation.
- **RAG:** `core/rag.py` ingests local PDF, TXT, and Markdown documents from `knowledge_base/`, stores chunks and deterministic feature-hash embeddings in SQLite, and returns matching excerpts with source citations.
- **Memory:** `core/memory.py` stores approved memories in local SQLite. The chat can propose a memory, but it is saved only after explicit user approval in the UI.
- **Deterministic Math:** `core/gross.py` and `core/pay.py` calculate gross, commission, and monthly compensation. `core/finance_math.py` calculates loan and lease payments, trade equity, and vehicle-cost break-even. These deterministic functions use decimal arithmetic and return audit trails; the UI and agent do not calculate them independently.
- **Vehicle Data:** `core/nhtsa.py` provides allowlisted VIN decoding and vehicle recall lookup tools. NHTSA responses are cached locally in SQLite.
- **Streamlit UI and storage:** `ui_streamlit/` contains the dashboard and pages for deal entry, chat, sales history, document uploads, memory, and knowledge. SQLAlchemy persists application data in `data/govinda.db`.

The Gemini API key belongs in a local `.env` file as `GEMINI_API_KEY=...`. The active assistant model and pay-plan settings are in `data/config.yaml`. Do not commit credentials or personal customer information.

## Setup

From PowerShell in the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Add your Gemini API key to `.env`, then launch the app as described below. If you already use a `venv` folder instead of `.venv`, the launch script supports that too.

## How to use daily

1. Double-click `Start_GOVINDA.bat` from the project directory. It uses `.venv` or `venv` when present, otherwise it runs the system Python. Python dependencies must be installed in the selected environment.
2. To make launching easier, create a Windows desktop shortcut to `Start_GOVINDA.bat`.
3. Use the Streamlit sidebar to open the dashboard, deal entry, Ask GOVINDA, sales log, memory, and knowledge pages. Review proposed deal or memory changes and explicitly confirm before saving.
4. Keep `.env` configured with a valid Gemini API key for chat responses.

**Microphone privacy:** Do not speak customer personally identifiable information (PII) into the microphone. Voice recordings are sent to Google for transcription, and chat messages are sent to Gemini. Keep SSNs, full names, full addresses, account numbers, credit applications, passwords, and API keys out of both voice and chat. Transcripts and conversation history may be stored locally in the GOVINDA database.

## How to add a new tool

1. Implement the operation as a focused Python function in `core/tools.py` (or in the appropriate `core/` module and import it there). Keep calculations deterministic in `core/`; validate inputs and return useful errors rather than success-shaped defaults.
2. Add a matching function definition to `TOOL_SCHEMAS` in `core/tools.py`. Describe the tool clearly, list its parameters and required fields, and set `additionalProperties` to `False`.
3. Add the tool's name and function to `TOOL_FUNCTIONS`. The agent only executes functions in this allowlist.
4. Add focused tests for valid inputs, invalid inputs, and any important confirmation or persistence behavior. Run the full suite with `python -m pytest`.
5. If the tool can create or change persistent data, return a reviewable draft first and require explicit user confirmation before saving. Do not expose PII or secrets to the model.

## Tests

```powershell
python -m pytest
```

## Troubleshooting

- **`GEMINI_API_KEY` is missing:** Confirm `.env` is in the repository root and contains `GEMINI_API_KEY=...`. Restart the app after editing the file.
- **The database was not created:** GOVINDA creates `data/govinda.db` when the app initializes its schema. Run Streamlit from the repository root and ensure the `data/` directory is writable. The System Health page reports database status.
- **Streamlit port 8501 is already in use:** Stop the other Streamlit process, or use another port:

  ```powershell
  python -m streamlit run ui_streamlit/app.py --server.port 8502
  ```

- **Speech recognition permission or microphone failure:** Allow microphone access in Windows Privacy & security settings and in the browser's site permissions, then reload the app. Speech transcription also requires an internet connection; use typed chat if microphone access is unavailable.
