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

## Clean-slate implementation order

1. Establish `core/` calculation contracts and validated, config-driven pay-plan terms from the salesperson's written plan. Do not invent rates, minis, thresholds, or other compensation defaults.
2. Add and test deterministic payment, commissionable-front, and monthly compensation functions. The desk-provided front gross is final under the confirmed Option A rule; never subtract trade over-allowance from it again. Optional invoice, pack, and holdback estimators are labeled estimates and cannot override it. Encode explicit inclusion flags for holdback, doc fee, and factory incentives.
3. Build the first Streamlit screen as a live pencil showing payment, commissionable gross, mini status, pay, and the formula as the user types. Keep draft inputs ephemeral until the user reviews and confirms a save.
4. Add local SQLite/SQLAlchemy persistence for explicitly confirmed records when needed. Preserve the local-only, minimal-customer-data policy and use a salesperson-chosen nickname rather than a full name from a document.
5. Add FastAPI, the React/TypeScript/Vite/Tauri UI, ChromaDB, and the OpenAI Responses API provider integration only in their later milestones, all reusing `core/` and respecting explicit review/confirmation boundaries.

No code has been moved, rewritten, or deleted. This document records a clean-slate path; it does not authorize implementation of later milestones. Document upload is expressly out of scope for the first live-pencil milestone.
