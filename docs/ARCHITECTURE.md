# GOVINDA Architecture

## Scope and status

GOVINDA is a local, single-user desk assistant for one Chevrolet salesperson. The first UI is Streamlit. Python `core/` owns deterministic business rules and is shared by the UIs and the later FastAPI backend. This document describes the target structure; the workspace is currently a clean slate, so none of these components are implemented yet.

The first milestone is a live deal pencil. It does not include document upload, automatic deal or memory creation, or automatic sending of messages. Later components below are architectural targets, not authorization to build them in this milestone.

## Target repository structure

```text
GOVINDA/
  core/
    config/              # Explicit, validated written pay-plan configuration
    calculations/        # Payment, deal commission, and monthly compensation rules
    audit.py             # Calculation inputs, formula, and result
  ui_streamlit/
    app.py               # Primary local UI; live-pencil screen
  backend/               # Later: FastAPI adapter over core/
  frontend/              # Later: React + TypeScript + Vite, packaged with Tauri
  data/                  # Local SQLite database; runtime data, never committed
  tests/                 # pytest tests for core/ calculations and contracts
  docs/
  .env                   # Local secrets only; never committed
```

The exact module split can follow the existing codebase conventions once implementation begins. `core/` is the single source of truth; UI and API layers validate and present data, but do not independently calculate pay.

## Responsibilities

- **`core/`** validates explicit configuration and inputs, calculates payment and compensation, and returns an audit record containing inputs, formula, and result. Every displayed dollar amount must come from a deterministic function here, with a pytest test.
- **`ui_streamlit/`** is the primary UI now. It collects inputs, shows the live pencil and formula, surfaces missing configuration, and presents review/confirm steps before consequential persistence or actions.
- **`backend/`** is a later FastAPI interface that calls the same `core/` functions. It must not fork calculation rules.
- **`frontend/`** is a later premium UI (React, TypeScript, Vite, Tauri). It will consume the same backend/core contracts and will not calculate compensation itself.
- **SQLite + SQLAlchemy** provide local persistence at `data/govinda.db`. The database is local runtime data, excluded from version control. Draft pencil edits remain unsaved until reviewed and explicitly confirmed; no deal or memory is auto-saved.
- **ChromaDB** is a later, local vector store for approved context/memory use. It is not required for the first live-pencil milestone and does not replace SQLite for structured deal records.
- **The OpenAI Responses API** is accessed only through a provider abstraction, with model IDs configured through environment variables and API keys in `.env`. The LLM reasons and communicates; it does not calculate compensation or invent vehicle facts, customer data, or memories. Calculation results and their audit trails come from `core/`.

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
                            local ChromaDB / provider abstraction
                                           |
                                  OpenAI Responses API
```

For the first milestone, Streamlit calls `core/` directly. Later UI/API adapters continue to call the same calculation functions. ChromaDB and the LLM are optional context/reasoning services; neither is in the deterministic pay-calculation path.

## Live pencil and compensation rules

The first screen is a live pencil. As inputs change, it displays payment, commissionable gross, mini status, and salesperson pay, with the applicable formula visible. Payment inputs and any tax, fee, rate, or term assumptions must be explicit; absent values are requested or clearly marked unavailable, never silently defaulted.

The desk-provided `commissionable_front` is the authoritative primary pay input. Invoice, pack, and holdback are optional estimator fields, clearly labeled **estimate**; once the desk number is entered, estimates cannot replace or silently change it. The UI and audit record identify the source of every amount.

The written pay plan is required configuration. There are no default commission rates, mini amounts, thresholds, or bonus rules. If required plan terms are missing or invalid, `core/` reports that the calculation cannot be completed rather than producing a guessed payout. Configuration flags control whether holdback, doc fee, or factory incentives are included; each is excluded unless its flag explicitly enables inclusion.

The confirmed desk rule is Option A: desk-provided front gross is final, and trade over-allowance must not be subtracted from it again. The database's `front_gross` field stores that desk amount; the pay input is treated as the authoritative commissionable-front value. Trade allowance and ACV may be retained as deal context, but they do not trigger another adjustment to desk gross.

Volume bonuses and any retroactive commission-rate change are calculated over the month, not per isolated deal. Monthly inputs include half-deals (`0.5`) and unwinds, and the month is recalculated from those included deals under the written plan. A single deal's live pencil may show its provisional effect, but cannot claim a monthly bonus or retro rate without the month's confirmed deal set.

All calculation outputs include their inputs, formula, and result. The UI distinguishes desk-entered values, configured terms, estimates, and calculated results so an estimate cannot be mistaken for a desk figure.

## Privacy and consequential actions

GOVINDA runs on the salesperson's PC for one salesperson. Customer labels are nicknames chosen by the salesperson, never full names extracted from documents. Do not collect or store customer SSNs, full addresses, credit applications, or account numbers; do not place such data in prompts, logs, or the database. Use only the minimum local reference needed, such as the chosen nickname or an internal/stock identifier.

No document upload is part of this milestone. Do not auto-save a memory, create a deal, or send a message. Show a review/confirm step before persistence or another consequential action. Keep API secrets in `.env`, out of frontend code and version control.
