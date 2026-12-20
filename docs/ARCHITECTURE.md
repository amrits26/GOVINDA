# GOVINDA Architecture

## Scope and status

GOVINDA is a local, single-user desk assistant for one Chevrolet salesperson. The first UI is Streamlit. Python `core/` owns deterministic business rules and is shared by the UIs and the later FastAPI backend. The local foundation, audited gross/pay calculations, and Streamlit sales workflows are implemented; FastAPI and the premium frontend remain later targets.

The first milestone is a live deal pencil. Deal documents can be extracted and parsed locally; the review form requires explicit confirmation before saving. The Streamlit UI also includes reconciliation, goal tracking, daily coaching, inventory, and system health pages.

## Target repository structure

```text
GOVINDA/
  core/
    config.py             # Validated local YAML pay-plan loader
    db.py                 # SQLAlchemy schema and local SQLite setup
    assistant.py          # Gemini provider and bounded tool-calling agent
    gross.py              # Gross estimates and audit trails
    pay.py                # Deal compensation and monthly volume tiers
    finance_math.py       # Customer loan, lease, trade-equity, and break-even math
    nhtsa.py              # NHTSA VIN decoding, recalls, and local response cache
    tools.py              # Allowlisted deterministic agent tools
    inventory.py          # Inventory CSV import, normalization, and lookup
    sales_log.py          # Filtered deal reporting and compensation summary
    document_parser.py    # Local PDF/image text extraction and field parsing
    deal_storage.py       # Reviewed upload calculations and database writes
    memory.py             # Explicitly approved persistent memories
    rag.py                # Local document ingestion and vector retrieval
    voice.py              # Google-backed speech recognition and local speech synthesis
  ui_streamlit/
    app.py                # Dark MTD command-center dashboard
    pages/
      1_Deal_Entry.py     # Live pencil and confirmed deal save
      2_Sales_Log.py      # Filtered saved-deal report and CSV export
      3_Ask_Govinda.py    # Local chat and confirmed tool actions
      4_Upload_Deals.py   # Local PDF/image extraction and reviewed deal entry
      5_Memory.py         # View, edit, and delete approved memories
      6_Knowledge.py      # Upload, ingest, and remove local reference documents
      7_Reconciliation.py # Compare weekly calculated pay and office stock numbers
      8_Goals.py          # Create sales goals and track actuals against pace
      9_Coaching.py       # Private daily check-ins and activity trends
      10_Inventory.py     # Import, search, and filter vehicle inventory
      11_System_Health.py # Inspect local database, API configuration, and modules
  backend/               # Later: FastAPI adapter over core/
  frontend/              # Later: React + TypeScript + Vite, packaged with Tauri
  data/                  # Local SQLite database; runtime data, never committed
  tests/                 # pytest tests for core calculations and schema
  test_math.py           # Standalone mock-deal audit demonstration
  docs/
  .env                   # Local secrets only; never committed
```

The exact module split can follow the existing codebase conventions once implementation begins. `core/` is the single source of truth; UI and API layers validate and present data, but do not independently calculate pay.

## Responsibilities

- **`core/`** validates explicit configuration and inputs, calculates payment, compensation, and customer-finance estimates, and returns an audit record containing inputs, formula, and result. Every displayed dollar amount must come from a deterministic function here, with a pytest test.
- **`ui_streamlit/`** is the primary UI now. It collects inputs, shows the live pencil and formula, surfaces missing configuration, and presents review/confirm steps before consequential persistence or actions.
- **`backend/`** is a later FastAPI interface that calls the same `core/` functions. It must not fork calculation rules.
- **`frontend/`** is a later premium UI (React, TypeScript, Vite, Tauri). It will consume the same backend/core contracts and will not calculate compensation itself.
- **SQLite + SQLAlchemy** provide local persistence at `data/govinda.db`. The database is local runtime data, excluded from version control. Draft pencil edits remain unsaved until reviewed and explicitly confirmed; no deal or memory is auto-saved.
- **Sales Log and deal-document parsing** read local SQLite deal/pay records and perform PDF extraction and image OCR on-device. Parsed values are estimates for review, not trusted automatically; saving requires user confirmation. Deal uploads and extracted text are not sent to the LLM or retained.
- **Persistent memory** is stored in SQLite. Chat proposals are never written until the user explicitly approves them; only approved memories are returned by search. The Memory Management page allows editing and deletion.
- **Knowledge retrieval** stores document chunks and deterministic local feature-hash embeddings in SQLite. PDF, TXT, and Markdown files in `knowledge_base/` can be ingested, searched, and removed from the Knowledge Base page. Search results include source filenames for citations. Retrieved excerpts are passed to Gemini when answering a chat query; original files and embeddings remain local.
- **Voice interaction** uses Streamlit audio capture and Google's free speech-recognition endpoint for transcription; the recording is sent to Google and requires internet access. Response audio is synthesized locally with `pyttsx3` on a background worker so chat rendering stays responsive.
- **The dashboard** presents month-to-date units, gross, and pay, recent deals, and progress toward the next configured volume tier in a dark command-center layout.
- **Weekly reconciliation** compares calculated deal pay for a selected date range with office washout pay, reports the variance and deals missing from either stock list, shows deal calculation audit trails, and saves a reconciliation with optional notes.
- **Sales goals** creates daily, weekly, monthly, or yearly unit/gross/pay targets, displays actual progress against linear pace, and charts saved progress snapshots for active goals.
- **Daily coaching** records a private activity check-in (contacts, appointments, demos, write-ups, deals closed, and notes), summarizes 14-day trends, and links to Ask GOVINDA with a coaching prompt. Notes must not contain customer-identifying information.
- **Inventory** imports and updates vehicles from a user-provided CSV, displays import errors and counts, and supports searching imported inventory by make, model, condition, and maximum price. A public recommendation feed is best-effort and is not saved locally; imported vehicles older than seven days are counted as stale.
- **Customer finance** calculations in `core/finance_math.py` provide deterministic loan and lease payment estimates, trade equity, and vehicle-cost break-even. The allowlisted tools are `calculate_loan_payment`, `calculate_lease_payment`, `calculate_trade_equity`, and `calculate_break_even`.
- **NHTSA vehicle data** is exposed through the allowlisted `decode_vin` and `get_vehicle_recalls` tools in `core/tools.py`. `core/nhtsa.py` caches responses in the local SQLite table `govinda_nhtsa_cache` with a 24-hour time-to-live.
- **System health** checks the local SQLite database using read-only access, reports table and selected data counts, checks whether the Gemini API key loads, and imports the core modules to surface failures.
- **The Gemini OpenAI-compatible chat API** is accessed through `core/assistant.py`, with the model configured in `data/config.yaml` and the API key in `.env`. The bounded agent loop can call only the allowlisted deterministic tools in `core/tools.py`; Python executes them and the LLM summarizes their results. `log_new_deal` stages a draft and only inserts after explicit user confirmation. The LLM does not calculate compensation or invent vehicle facts, customer data, or memories. Calculation results and their audit trails come from `core/`.

## Data flow

```text
                    NOW: local Streamlit app
  salesperson
      |
      v
  ui_streamlit/app.py  -- explicit inputs + validated pay-plan config --> core/
      ^                                                               |
      |                                                               v
      +--- live values + visible formula + audit (inputs/formula/result)
                                                                      |
                                  reviewed, confirmed save only       v
                                                            SQLite / SQLAlchemy

  Later: FastAPI ---------------------> core/ <---------------- React/Vite/Tauri
                                           |
                           approved context| (not calculations)
                                           v
                               local SQLite retrieval
                                           |
                              Gemini chat/tool loop
```

For the first milestone, Streamlit calls `core/` directly. Later UI/API adapters continue to call the same calculation functions. Local memory and knowledge retrieval support the LLM but are not in the deterministic pay-calculation path.

## Live pencil and compensation rules

The first screen is a live pencil. As inputs change, it displays payment, commissionable gross, mini status, and salesperson pay, with the applicable formula visible. Payment inputs and any tax, fee, rate, or term assumptions must be explicit; absent values are requested or clearly marked unavailable, never silently defaulted.

The formula front is an estimate. If `desk_commissionable_front` is provided, it always overrides that estimate for pay; if it is absent, any estimate-based projection must be identified as provisional. The UI warns when desk front differs from formula front, and the audit record identifies the value and source used.

The written pay plan is required configuration. Flat-per-unit and front percentage do not stack; use the higher base amount. Below the mini threshold, pay the mini; add the flat only when `flat_stacks_on_mini` is explicitly true (the configured value is false). CSI is a monthly gate, not a deal bonus, and is included in monthly pay only when the gate is explicitly marked met. Holdback appears in total gross as **House Holdback (Not Commissionable)**. Holdback, doc fee, and factory incentives are excluded from commissionable gross unless an explicit inclusion flag enables them.

The confirmed desk rule is Option A: desk-provided front gross is final, and trade over-allowance must not be subtracted from it again. The database's `front_gross` field stores the effective pay basis. Formula trade net equity is `allowance - ACV`: a positive value is labeled **Over-Allowance** and reduces estimated front gross; a negative value is labeled **Equity**. Neither label changes an entered desk front.

Volume bonuses and any retroactive commission-rate change are calculated over the month, not per isolated deal. Monthly inputs include half-deals (`0.5`) and unwinds, and the month is recalculated from those included deals under the written plan. A single deal's live pencil may show its provisional effect, but cannot claim a monthly bonus or retro rate without the month's confirmed deal set.

All calculation outputs include their inputs, formula, and result. The UI distinguishes desk-entered values, configured terms, estimates, and calculated results so an estimate cannot be mistaken for a desk figure.

## Privacy and consequential actions

GOVINDA runs on the salesperson's PC for one salesperson. Customer labels are nicknames chosen by the salesperson, never full names extracted from documents. Do not collect or store customer SSNs, full addresses, credit applications, or account numbers; do not place such data in prompts, logs, or the database. Use only the minimum local reference needed, such as the chosen nickname or an internal/stock identifier.

Do not auto-save a memory, create a deal, or send a message. Show a review/confirm step before persistence or another consequential action. Keep API secrets in `.env`, out of frontend code and version control.
