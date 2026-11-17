# GOVINDA Migration Inventory

## Current state

The GOVINDA workspace was empty when inspected. It contains no application, business logic, UI, database, dependency configuration, tests, or existing documentation. There is therefore no implementation to migrate and no behavior that can be verified against an existing system.

## Inventory and disposition

| Area | Existing state | Disposition |
| --- | --- | --- |
| Business logic and pay calculations | None | Nothing to move. Implement deterministic calculations in `core/` when the written pay plan is available. |
| UI | None | Nothing to keep or rewrite. Build `ui_streamlit/` as the primary UI for the initial live-pencil milestone. |
| Storage | None | Nothing to migrate. Add local SQLite + SQLAlchemy only when persistence is needed; require review/confirmation before saving. |
| Tests | None | Nothing to preserve. Add pytest coverage for every new calculation in `core/`. |
| Configuration and secrets | None | Nothing to migrate. Add explicit pay-plan configuration; keep API keys in an uncommitted `.env`. |
| Documents and customer records | None | No upload or extraction workflow in this milestone. Do not introduce SSNs, full addresses, or credit applications. |
| Existing files to delete | None | Nothing to delete. |

## Implementation status

The Foundation, config-driven gross/pay calculations, local SQLite persistence, MTD dashboard, and Streamlit Deal Entry flow have been implemented. The UI uses desk commissionable front over the formula estimate, selects the higher of flat or front percentage, uses an explicit non-stacking mini default, and gates CSI monthly. The user-provided YAML is loaded as supplied; its terms have not been independently verified against a separate written pay plan. Desk front gross follows the confirmed Option A rule and is not adjusted for trade over-allowance a second time. Draft calculations are preview-only until explicitly confirmed and saved.

No legacy code was moved, rewritten, or deleted because the workspace was a clean slate. FastAPI, the React/TypeScript/Vite/Tauri UI, ChromaDB, and the OpenAI Responses API provider remain later milestones. Document upload remains out of scope.
