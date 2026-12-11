# Submission

- Name: Khabab
- Submission date (YYYY-MM-DD): 2026-12-08
- Hours actually spent: ~6.5 hours (implementation + verification + write-up)
- Repository / how to run it: `python start.py` (opens `http://localhost:8000`; starts `accounting_api.py` on `:8080` automatically). See `README.md`.

## 1. Understanding the request

**What the client described:** Accounting staff manually enter incoming PDF and scanned supplier invoices every month, causing month-end overtime and a near double-payment from a typo. The CEO asked whether AI can read invoices and enter them into the existing accounting API.

**What I actually set out to solve:** Automate the repetitive reading and data-entry work **without ever allowing an unverified, duplicate, or mathematically inconsistent invoice to reach the accounting system**. In accounts payable, one wrong payment or double payment costs far more than saving a few seconds of human confirmation. Therefore, the system splits responsibility strictly:
1. **AI reads** what is printed on the document (including layout, Japanese text, and handwritten notes/stamps) — never doing math or inventing normalized formats.
2. **Deterministic code parses and verifies** every amount, date (including Japanese era dates `和暦`), tax bracket, supplier match, and duplicate rule.
3. **Humans decide** on exceptions (handwriting changes, supplier math errors, unknown suppliers) and click one button to register verified batches.

## 2. What you would have asked the client

| What you wanted to ask | The assumption you made | Why |
|---|---|---|
| Should clean invoices auto-register without a human click, or require batch approval? | Auto-mark as `Ready` when all deterministic checks pass, and require a single human click ("Register N ready") to post. | The CEO specifically cited fear of paying an invoice twice. A 1-click batch approval gives ~95% of the time savings while keeping accountability. |
| When a supplier's printed total has a 1 JPY math error (like `invoice_09.pdf`: 134,088 + 13,408 = 147,496 vs printed 147,497), should we adjust it or hold it? | Never silently alter a supplier's billed amount. Flag it as a blocking check (`Needs review`) and provide a **Hold** workflow to request a corrected invoice. | Posting a number different from the legal invoice document creates audit and payment reconciliation issues. |
| How should handwritten annotations like `→3/15 に変更` on `invoice_08.jpg` be handled? | Extract annotations separately with `affects_field` + `suggested_value`, flag as a warning (`Needs review`), and require explicit **Apply** or **Keep printed** confirmation (logged in the audit trail). | Handwritten changes may be authorized or unverified; the system should surface them clearly rather than silently overriding printed terms. |
| How do new suppliers (like `invoice_10.jpg`, 新星ロジスティクス株式会社) get added when the API partner master is read-only? | Block registration (`Blocked`) and group unknown suppliers into a **Partner Requests** queue with one-click copy of name, T-number, and address, plus a **Refresh master & retry** button. | The accounting API has no `POST /partners` endpoint, so partner onboarding must remain an accounting workflow. |
| Are multi-page invoices, negative discount lines (`△30,000`), and mixed 8%/10% tax rates common? | Built first-class support for all three in both the extraction schema and deterministic verifier. | All three appeared in the 12 two-month samples (`invoice_02`, `03`, `08`, `12`), so they are routine in production. |
| What about non-invoice documents (quotes `見積書`, delivery notes `納品書`) accidentally dropped into the inbox? | Include an `is_invoice` classification check that blocks registration if the document is not an invoice. | Shared office scanner folders routinely mix quotes and delivery slips with invoices. |

## 3. Scoping decisions

**What you built**
- **End-to-end multimodal extraction pipeline** (`backend/app/extraction/`) supporting text-layer PDFs (sending both rendered pages and embedded text via PyMuPDF), scanned PDFs, and images (JPG/PNG/WEBP/TIFF), backed by Gemini 2.5 Flash structured JSON output with exponential-backoff retry and SHA-256 response caching.
- **Deterministic parsing & 12-check verification engine** (`backend/app/verification/`) covering Japanese era dates (`令和`/`平成`/`昭和`), `△`/`▲` negative amounts, partner master resolution (T-number exact → normalized name/alias → fuzzy), multi-layer duplicate detection (file hash, `(partner_code, invoice_number)`, 7-day fuzzy window, and live ledger check), line-item math, per-tax-code floor rounding, header-vs-table total cross-check, PDF text-layer hallucination check, and handwritten annotation gating.
- **Interactive light-theme Review UI** (`web/`): Dashboard, Inbox (drag-and-drop multi-upload + batch register), split-pane Review Workspace (zoom/pan/rotate multi-page viewer, inline line-item editor, Printed vs Recomputed reconciliation table, annotation Apply/Dismiss, JSON payload preview modal, keyboard shortcuts), live Ledger reconciliation, Partner Master & Requests, immutable Audit Activity log, and Settings.
- **Zero-friction reviewer demo & test suite:** `python start.py` single command, 25 pytest unit/golden tests, `scripts/eval.py` accuracy evaluator, and recorded replay fixtures when `GEMINI_API_KEY` is not set.

**What you left out, and why**
- **Authentication / RBAC / multi-tenant users:** Out of scope for a single-company prototype; in production this would sit behind company SSO (Google Workspace / Entra ID) with role-based approval limits.
- **Email / Google Drive / scanner watch-folder ingestion:** Easy to add on top of `POST /api/invoices`, but manual drag-and-drop + batch upload was higher priority to prove extraction and verification first.
- **Background job queue (Celery/Redis) & Postgres:** SQLite (WAL mode) + `asyncio.Semaphore` concurrency is simpler, zero-dependency, and easily handles 1,000+ invoices/month.
- **Bank-account change verification workflow:** The accounting API does not store bank details; handwritten notes are surfaced to reviewers, and bank-account fraud checks belong in a payment-run stage.

## 4. Design and technology choices

**End-to-end flow**
`Upload / Samples → PyMuPDF loader (pages + optional text layer) → Gemini 2.5 Flash (structured RawExtraction JSON, cached by SHA-256) → Deterministic normalizer (和暦, ¥/△ integers, partner match) → 12-check verification engine → SQLite + SSE live update → Human review / 1-click batch register → Mock Accounting API (:8080)`

**Key choices & rejected alternatives**
- **Gemini 2.5 Flash (native multimodal PDF + image + JSON schema):** Strong Japanese OCR and table layout understanding at ~¥0.3–0.5 per invoice, with a free tier so reviewers can test live without billing friction. *Rejected:* Tesseract + regex (fragile across supplier layouts and blind to handwriting); GPT-4o / Claude (excellent quality, but no free API tier and ~5–10× higher cost per page).
- **Raw-string extraction + deterministic Python verification:** The LLM returns printed strings (`"令和8年2月5日"`, `"△30,000"`). Python parses them and checks every arithmetic rule. *Rejected:* Letting the LLM output normalized ISO dates and computed totals directly (hides silent rounding/date mistakes).
- **FastAPI + Pydantic v2 + SQLite:** Single-process Python backend that matches the Python 3.12 toolchain and serves the built React bundle directly on `:8000` with zero external infrastructure.
- **React + TypeScript + Tailwind CSS v4 + TanStack Query:** Enables a responsive split-pane document viewer (zoom/pan/rotate/multi-page) and inline line-item grid with live recomputation. *Rejected:* Streamlit (fast to scaffold, but poor ergonomics for side-by-side invoice inspection and keyboard-driven review).

## 5. How you used AI, and how you checked it

**What you delegated to AI**
- Reading unstructured Japanese invoice layouts (PDFs and scans), extracting line items across multiple pages, transcribing printed header/table fields verbatim, detecting handwritten notes/stamps (`受領`, `至急`, `→3/15 に変更`), and self-reporting blurry or ambiguous fields (`low_confidence_fields`).

**How you verified the output**
1. **Arithmetic & tax recomputation (`line_math`, `subtotal`, `tax`, `total`):** Recomputes `qty × unit_price`, sum of lines, and `floor(base × rate)` per tax code (`T10`, `T08`), comparing against both the table total and the boxed header total (`御請求金額`).
2. **PDF text-layer cross-check (`text_layer`):** For text-layer PDFs (`invoice_01`–`03`), every extracted integer amount must exist in the raw PyMuPDF text layer — catching digit hallucinations deterministically.
3. **Partner master & date validation (`partner`, `dates`):** Matches `registration_no` first (immune to company name aliases like `ヤマダ製作所`), converts `和暦` in code, and enforces `due_date >= issue_date`.
4. **Multi-layer duplicate guard (`duplicate`):** Checks SHA-256 hash, `(partner_code, invoice_number)`, 7-day fuzzy `(partner, total)` window, and live `GET /invoices` ledger before posting.
5. **Automated test & eval harness:** `pytest` (25 tests) + `scripts/eval.py` scoring all 12 invoices against hand-verified golden JSON fixtures (`96/96` fields).

**A case where the AI / naive pipeline gets it wrong**
- **`invoice_09.pdf` (scanned PDF, no text layer):** The supplier printed Subtotal `134,088`, Tax 10% `13,408` (rounded down), and Total `147,497` — off by +1 JPY (`134,088 + 13,408 = 147,496`). A naive LLM prompt asked to "extract valid accounting JSON" often silently "fixes" the total to `147,496` or fails with an unexplained API `422 AMOUNT_MISMATCH`. Because our prompt forbids arithmetic and our verifier compares printed vs recomputed totals, it surfaces `Δ +1` explicitly and guides staff to place the invoice on **Hold** and request a corrected invoice.
- **`invoice_08.jpg` (red handwriting):** On initial visual inspection, the red handwritten mark `→3/15 に変更` near the bottom-left sits close to both the due date and bank-account lines and can be misread as a bank-account edit. Flagging handwritten annotations as warnings requiring human confirmation prevents an incorrect automated assumption from being posted silently.

## 6. Integrating with the accounting system

- **Strict schema & date/integer constraints:** Enforced in `normalize_extraction()` and `build_payload()`, previewed as exact JSON before `POST /invoices`.
- **Per-tax-code floor rounding:** Mirrored identically in both backend (`backend/app/verification/checks.py`) and frontend (`web/src/lib/tax.ts`) so `AMOUNT_MISMATCH` is caught before hitting the API.
- **Read-only partner master (`PARTNER_NOT_FOUND`):** Checked locally against `GET /partners`; unknown suppliers are routed to the Partner Requests queue with retry support.
- **Duplicate protection (`409 DUPLICATE_INVOICE`):** Caught locally before posting; API `409` remains a second line of defense.
- **In-memory API reset detection:** The Ledger view reconciles `GET /invoices` against local `registered` records and displays a mismatch banner if the accounting API was restarted.

| Invoice | Result | How you handled it |
|---|---|---|
| `invoice_01.pdf` | Registered (`ACC-0001`) | Text PDF; lump-sum `式` line (`qty/unit_price: null`); 13/13 checks passed. |
| `invoice_02.pdf` | Registered (`ACC-0002`) | 2-page PDF with 26 line items; all 26 lines extracted and summed to ¥1,419,080; 13/13 checks passed. |
| `invoice_03.pdf` | Registered (`ACC-0003`) | Mixed 8% (`T08`) and 10% (`T10`) lines; floor rounding verified (`floor(75840×0.08)=6067`); 13/13 passed. |
| `invoice_04.jpg` | Registered (`ACC-0004`) | Scanned image with `受領 1/20 経理` receipt stamp; classified as non-field annotation (`info`), not a date. |
| `invoice_05.jpg` | Registered (`ACC-0005`) | Scanned image with `式` lump-sum lines; 12/12 checks passed. |
| `invoice_06.jpg` | Registered (`ACC-0006`) | Printed supplier alias `ヤマダ製作所` matched to `P-1001` via registration number `T1010001000101`. |
| `invoice_07.jpg` | Blocked (`Duplicate`) | Scanned duplicate of `invoice_01.pdf` (`P-1001` + `YM-2026-0107`); blocked locally before calling API. |
| `invoice_08.jpg` | Reviewed → Registered (`ACC-0009`) | Mixed tax + `至急` + red handwritten `→3/15 に変更`; flagged `Needs review`; after reviewer clicked **Apply 3/15**, `due_date` updated to `2026-03-15` and registered cleanly. |
| `invoice_09.pdf` | Held (`Needs review → Held`) | Scanned PDF with supplier math error (printed ¥147,497 vs computed ¥147,496, `Δ +1`); Register disabled; placed on Hold to request a corrected invoice. |
| `invoice_10.jpg` | Blocked (`Partner master`) | `新星ロジスティクス株式会社` (`T9090009000909`) not in `/partners`; routed to Partner Requests queue. |
| `invoice_11.jpg` | Registered (`ACC-0007`) | Japanese era dates `令和8年2月5日` / `令和8年3月31日` converted deterministically to `2026-02-05` / `2026-03-31`. |
| `invoice_12.jpg` | Registered (`ACC-0008`) | Discount line `値引き △30,000` parsed as `-30000`; subtotal/tax verified; 12/12 checks passed. |

## 7. Cost, limits, and risk in production

- **Cost per invoice** (and what makes it up): ~\$0.002–\$0.003 (~¥0.3–¥0.5) on Gemini 2.5 Flash. A typical 1-page scan is ~1,200–1,800 input tokens (image + system prompt) at \$0.30/1M tokens plus ~400–800 output tokens at \$2.50/1M tokens. Multi-page invoices (e.g. 26 lines) cost ~\$0.006. SHA-256 caching makes re-uploads free.
- **Monthly cost at 1,000 invoices per month**: ~\$2.50–\$4.00/month (~¥400–¥600/month) for LLM inference, plus negligible hosting (a single small container / VM ~\$10–\$20/month).
- **Processing time per invoice**: ~2–4 seconds per invoice on Gemini 2.5 Flash (higher for 2+ page dense tables); with 3 concurrent workers, a batch of 50 month-end invoices completes in ~1 minute.
- **Where this breaks first**:
  1. **Month-end burst traffic vs free-tier RPM limits** (Gemini free tier caps RPM/RPD; production requires a paid tier with backoff + durable queue).
  2. **Poor scan quality / heavy handwriting / multi-invoice single PDFs** (a stack of 10 invoices scanned into one PDF needs a document-splitting step before extraction).
  3. **SQLite single-writer lock** once multiple accounting staff review concurrently (migrate to Postgres + object storage like S3/GCS).
- **How you would find out if something was registered incorrectly**:
  1. **Daily ledger reconciliation:** compare local registered records against the accounting system's ledger and alert on count/amount drift (already prototyped on `/ledger`).
  2. **Monthly supplier statement & payment-run check:** reconcile total payable per supplier against monthly statements (`合計請求書`) and bank transfer batches before releasing funds.
  3. **Audit trail + anomaly alerts:** alert if a reviewer overrides a printed total, if an invoice amount is >3× a supplier's trailing median, or if edit rates spike for a supplier (indicating layout drift or model regression).

## 8. What you would do with another 8 hours

1. **Multi-invoice PDF splitting & email/Drive auto-ingestion:** Office copiers often scan a stack of invoices into one PDF, and suppliers email PDFs directly. Adding automatic page-boundary splitting + an inbox poller removes the remaining manual upload step.
2. **Live Gemini benchmark & prompt regression suite in CI:** Run `scripts/eval.py` across a larger synthetic + real corpus (blurred scans, skewed tables, 3+ pages, non-invoice decoys) and track field-level precision/recall + latency on every prompt or model update.
3. **Production hardening (Auth, Postgres, S3, durable queue):** Replace SQLite/local disk with Postgres + encrypted object storage, add Google Workspace SSO + role-based approval thresholds (e.g. invoices >¥1,000,000 require manager sign-off), and add bank-account change fraud checks.
