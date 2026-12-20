# GOVINDA Migration Inventory

## Current state

The original migration assessment started from a clean workspace with no existing application to migrate. GOVINDA has since gained a local Streamlit application, Python business logic, SQLite persistence, and pytest coverage. The pages documented below are implemented in `ui_streamlit/pages/`; they extend the original deal-entry and dashboard workflows.

## Inventory and disposition

| Area | Existing state | Disposition |
| --- | --- | --- |
| Business logic and pay calculations | `core/` contains deterministic calculations and related workflows, including reconciliation, goals, coaching, and inventory. | Keep calculation and persistence behavior in `core/`; Streamlit pages present results and collect inputs. |
| UI | `ui_streamlit/` includes the dashboard and pages for deal entry, sales log, chat, deal uploads, memory, knowledge, reconciliation, goals, coaching, inventory, and system health. | Keep Streamlit as the current UI. FastAPI and the React/TypeScript/Vite/Tauri frontend remain later targets. |
| Storage | Local SQLite + SQLAlchemy back the application. Reconciliation records, goals and progress snapshots, check-ins, and imported inventory are persisted locally. | Continue using local persistence; public inventory recommendations are best-effort and are not saved. |
| NHTSA response cache | NHTSA VIN and recall responses use the local SQLite table `govinda_nhtsa_cache`. | The table is created lazily on first cache access with `CREATE TABLE IF NOT EXISTS`; no destructive migration is required. |
| Tests | pytest tests cover the implemented application. | Preserve existing tests and add focused pytest coverage for new business rules. |
| Configuration and secrets | Pay-plan configuration and API-key loading are part of the application. | Keep API keys in an uncommitted `.env`; do not expose secrets in UI code or version control. |
| Documents and customer records | Deal-document and knowledge workflows are implemented. The coaching page also stores user-entered activity notes. | Keep document extraction and retrieval local; require review before saving deal data. Do not enter customer-identifying information in coaching notes, or introduce SSNs, full addresses, or credit applications. |
| Existing files to delete | None | Nothing to delete. |

## Implementation status

The Foundation, config-driven gross/pay calculations, local SQLite persistence, MTD dashboard, and Streamlit sales workflows have been implemented. The UI includes weekly pay/stock reconciliation with saved results; daily, weekly, monthly, and yearly goals with pace and snapshot trends; daily check-ins and 14-day coaching trends; CSV-backed inventory search plus a non-persistent public recommendation feed; and local database, API-key, and module health checks. The user-provided YAML is loaded as supplied; its terms have not been independently verified against a separate written pay plan. Desk front gross follows the confirmed Option A rule and is not adjusted for trade over-allowance a second time. Draft calculations are preview-only until explicitly confirmed and saved.

No legacy code was moved, rewritten, or deleted because the workspace was a clean slate. FastAPI, the React/TypeScript/Vite/Tauri UI, ChromaDB, and the OpenAI Responses API provider remain later milestones.
