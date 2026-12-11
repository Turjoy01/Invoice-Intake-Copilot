# Invoice Intake Copilot

Automated Japanese supplier invoice intake, deterministic verification, human-in-the-loop review, and Accounting API registration for Sample Trading Co., Ltd.

## Quick Start (Single Command)

```bash
python start.py
```

`start.py`:
1. Starts the unmodified mock accounting API (`accounting_api.py`) on `http://localhost:8080`.
2. Builds the React frontend (`web/dist`) if not already built.
3. Starts the FastAPI backend + web UI on `http://localhost:8000` and opens your browser.

### Optional: Live AI Extraction (Gemini 2.5 Flash)

Copy `.env.example` to `.env` and add a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey):

```env
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-2.5-flash
```

- **With `GEMINI_API_KEY`:** Any uploaded PDF (text or scanned) or image (JPG/PNG/WEBP/TIFF) is extracted live using Gemini 2.5 Flash multimodal structured output. Responses are cached by file SHA-256 in `data/extraction_cache/`.
- **Without `GEMINI_API_KEY`:** The app runs in **Demo Replay Mode** using hand-verified recorded extractions (`data/golden/`) for the 12 bundled sample invoices so reviewers can test the full workflow end-to-end without supplying a key.

## Architecture

- **`accounting_api.py`** — Unmodified mock accounting API from `TAKE_HOME.md` §8 (`:8080`).
- **`backend/app/`** — FastAPI + Pydantic v2 + SQLite (`:8000`):
  - `extraction/` — Document loader (PyMuPDF), multimodal Gemini extractor with retry/backoff & SHA-256 cache, replay fallback.
  - `verification/` — Deterministic parsers (Japanese era dates `令和`/`平成`/`昭和`, `△` negative amounts, tax rates), partner matcher (registration number → normalized name/alias → fuzzy), and 11+ verification checks.
  - `service.py` — End-to-end orchestration, duplicate detection (hash, partner+number, 7-day fuzzy, live ledger), audit trail, SSE live events.
- **`web/`** — React + TypeScript + Tailwind CSS v4 + TanStack Query light-theme UI:
  - Dashboard, Inbox (drag-and-drop upload + batch register), Split-pane Review Workspace (zoom/pan/rotate viewer, inline line-item editor, Printed vs Computed reconciliation, handwritten annotation apply/dismiss, payload preview modal), Accounting Ledger, Partner Master & Requests, Audit Activity Log, Settings.

## Running Tests & Evaluation

```bash
# Unit & golden verification tests (25 tests)
pytest -v

# Field-level accuracy evaluation against hand-verified golden fixtures
python scripts/eval.py
```
