import asyncio
import hashlib
import json
import shutil
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from .accounting import AccountingClient
from .config import Settings
from .db import Store, _dump, _load
from .extraction.documents import Document, load_document, render_page
from .extraction.extractors import ExtractionUnavailable, Extractor, build_extractor
from .schemas import (
    AnnotationState,
    Check,
    CheckLevel,
    Draft,
    Invoice,
    InvoiceSummary,
    Printed,
    RawExtraction,
    Status,
)
from .verification.checks import Context, DuplicateHit, run_checks
from .verification.normalize import normalize_extraction
from .verification.parsing import parse_amount, parse_date
from .verification.partners import Partner


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    def publish(self, event: dict[str, Any]) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass


class InvoiceService:
    def __init__(self, settings: Settings, store: Store, accounting: AccountingClient, extractor: Extractor | None = None):
        self.settings = settings
        self.store = store
        self.accounting = accounting
        self.extractor = extractor or build_extractor(settings)
        self.events = EventBus()
        self._partners: list[Partner] = []
        self._tax_codes: list[dict[str, Any]] = []
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_extractions)
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)

    def refresh_master(self) -> tuple[list[Partner], list[dict[str, Any]]]:
        try:
            self._partners = self.accounting.partners()
            self._tax_codes = self.accounting.tax_codes()
        except Exception:
            if not self._tax_codes:
                self._tax_codes = [
                    {"tax_code": "T10", "rate": 0.10, "label": "Consumption tax 10%"},
                    {"tax_code": "T08", "rate": 0.08, "label": "Consumption tax 8%"},
                ]
        return self._partners, self._tax_codes

    def _ensure_master(self) -> tuple[list[Partner], dict[str, float], dict[float, str]]:
        if not self._partners or not self._tax_codes:
            self.refresh_master()
        rates = {item["tax_code"]: float(item["rate"]) for item in self._tax_codes}
        rate_to_code = {float(item["rate"]): item["tax_code"] for item in self._tax_codes}
        return self._partners, rates, rate_to_code

    def health(self) -> dict[str, Any]:
        ok = self.accounting.is_healthy()
        if ok and not self._partners:
            self.refresh_master()
        return {
            "accounting_api": ok,
            "extractor": self.extractor.name,
            "model": self.extractor.model,
            "live_ai": self.extractor.name in {"gemini", "openai"},
        }

    def stats(self) -> dict[str, Any]:
        rows = self.store.list_rows()
        by_status: dict[str, int] = {}
        amount_by_status: dict[str, int] = {}
        calls = input_tokens = output_tokens = 0
        est_cost = 0.0
        for row in rows:
            st = row["status"]
            by_status[st] = by_status.get(st, 0) + 1
            draft = _load(row["draft_json"]) or {}
            amt = draft.get("total_amount") or 0
            amount_by_status[st] = amount_by_status.get(st, 0) + amt
            usage = _load(row["usage_json"]) or {}
            if usage:
                calls += 1
                input_tokens += usage.get("input_tokens", 0)
                output_tokens += usage.get("output_tokens", 0)
                est_cost += float(usage.get("cost_usd", 0.0))
        return {
            "by_status": by_status,
            "amount_by_status": amount_by_status,
            "total": len(rows),
            "registered_amount": amount_by_status.get(Status.registered.value, 0),
            "usage": {
                "calls": calls,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "est_cost_usd": round(est_cost, 6),
            },
        }

    def ingest_bytes(self, filename: str, content: bytes) -> InvoiceSummary:
        invoice_id = uuid.uuid4().hex[:12]
        safe_name = Path(filename).name
        dest = self.settings.uploads_dir / f"{invoice_id}_{safe_name}"
        dest.write_bytes(content)
        try:
            doc = load_document(dest)
        except Exception:
            dest.unlink(missing_ok=True)
            raise
        sha256 = hashlib.sha256(content).hexdigest()
        self.store.create_invoice({
            "id": invoice_id,
            "filename": safe_name,
            "file_path": str(dest),
            "mime_type": doc.mime_type,
            "page_count": doc.page_count,
            "sha256": sha256,
            "has_text_layer": doc.text_layer is not None,
            "status": Status.queued.value,
            "reason": "Waiting for extraction",
        })
        self.store.log("user", "uploaded", invoice_id, {"filename": safe_name, "pages": doc.page_count})
        summary = self._summary(invoice_id)
        self._emit(summary)
        return summary

    def ingest_samples(self) -> list[InvoiceSummary]:
        files = sorted(self.settings.samples_dir.iterdir())
        existing_names = {r["filename"] for r in self.store.list_rows()}
        created: list[InvoiceSummary] = []
        for path in files:
            if not path.is_file() or path.name in existing_names:
                continue
            created.append(self.ingest_bytes(path.name, path.read_bytes()))
        return created

    async def process_invoice(self, invoice_id: str, force: bool = False) -> Invoice:
        async with self._semaphore:
            return await asyncio.to_thread(self._process_sync, invoice_id, force)

    def _process_sync(self, invoice_id: str, force: bool = False) -> Invoice:
        row = self.store.get_row(invoice_id)
        if not row:
            raise KeyError(invoice_id)
        self.store.update_invoice(invoice_id, status=Status.processing.value, reason="Reading document with AI")
        self._emit(self._summary(invoice_id))

        try:
            doc = load_document(Path(row["file_path"]))
            result = self.extractor.extract(doc, row["sha256"], force=force)
            partners, _, rate_to_code = self._ensure_master()
            norm = normalize_extraction(result.raw, partners, rate_to_code)
            annotations = [AnnotationState(**a.model_dump()) for a in result.raw.annotations]
            self.store.update_invoice(
                invoice_id,
                extractor=result.source,
                match_method=norm.match.method,
                draft_json=_dump(norm.draft),
                printed_json=_dump(norm.printed),
                raw_json=_dump(result.raw),
                annotations_json=_dump(annotations),
                usage_json=_dump(result.usage) if result.usage else None,
                api_error_json=None,
            )
            self.store.log("ai", "extracted", invoice_id, {"source": result.source, "usage": result.usage})
            return self.reverify(invoice_id, parse_issues=norm.issues, doc_text=doc.text_layer)
        except ExtractionUnavailable as exc:
            self.store.update_invoice(invoice_id, status=Status.error.value, reason=str(exc))
            self.store.log("system", "extraction_unavailable", invoice_id, {"error": str(exc)})
            inv = self.store.get(invoice_id)
            assert inv
            self._emit(inv)
            return inv
        except Exception as exc:
            self.store.update_invoice(invoice_id, status=Status.error.value, reason=f"Extraction failed: {exc}")
            self.store.log("system", "extraction_failed", invoice_id, {"error": str(exc)})
            inv = self.store.get(invoice_id)
            assert inv
            self._emit(inv)
            return inv

    def reverify(self, invoice_id: str, parse_issues: list[Check] | None = None, doc_text: str | None = None) -> Invoice:
        row = self.store.get_row(invoice_id)
        if not row or not row["draft_json"]:
            raise KeyError(invoice_id)
        partners, rates, _ = self._ensure_master()
        draft = Draft.model_validate(_load(row["draft_json"]))
        printed = Printed.model_validate(_load(row["printed_json"])) if row["printed_json"] else Printed()
        raw = RawExtraction.model_validate(_load(row["raw_json"])) if row["raw_json"] else RawExtraction()
        annotations = [AnnotationState.model_validate(a) for a in (_load(row["annotations_json"]) or [])]

        if doc_text is None and row["has_text_layer"]:
            doc_text = load_document(Path(row["file_path"])).text_layer

        dup, possible_dup = self._find_duplicates(invoice_id, row["sha256"], draft)
        resolved_fields = {a.affects_field for a in annotations if a.affects_field and a.resolution}
        low_conf = [f for f in raw.low_confidence_fields if f not in resolved_fields]

        ctx = Context(
            tax_rates=rates,
            partner_codes={p.partner_code for p in partners},
            match_method=row.get("match_method") or "none",
            is_invoice=raw.is_invoice,
            duplicate=dup,
            possible_duplicate=possible_dup,
            annotations=annotations,
            low_confidence_fields=low_conf,
            text_layer=doc_text,
        )
        checks = [*(parse_issues or []), *run_checks(draft, printed, ctx)]

        current = Status(row["status"])
        if current in {Status.registered, Status.held, Status.rejected}:
            next_status, reason = current, row["reason"]
        else:
            next_status, reason = self._derive_status(checks)

        self.store.update_invoice(
            invoice_id,
            checks_json=_dump(checks),
            status=next_status.value,
            reason=reason,
            duplicate_of=dup.invoice_id if dup else None,
        )
        inv = self.store.get(invoice_id)
        assert inv
        self._emit(inv)
        return inv

    def _find_duplicates(self, invoice_id: str, sha256: str, draft: Draft) -> tuple[DuplicateHit | None, DuplicateHit | None]:
        rows = self.store.list_rows()
        rows.reverse()
        exact: DuplicateHit | None = None
        possible: DuplicateHit | None = None
        for other in rows:
            if other["id"] == invoice_id or other["status"] == Status.rejected.value:
                continue
            if other["sha256"] == sha256:
                exact = DuplicateHit(other["id"], other["filename"], "Identical file already uploaded")
                break
            od = _load(other["draft_json"]) or {}
            if draft.partner_code and draft.invoice_number and od.get("partner_code") == draft.partner_code and od.get("invoice_number") == draft.invoice_number:
                exact = DuplicateHit(other["id"], other["filename"], f"Same supplier & invoice number {draft.invoice_number}")
                break
            if (
                possible is None
                and draft.partner_code
                and draft.total_amount is not None
                and draft.issue_date
                and od.get("partner_code") == draft.partner_code
                and od.get("total_amount") == draft.total_amount
                and od.get("issue_date")
            ):
                delta = abs((date.fromisoformat(draft.issue_date) - date.fromisoformat(od["issue_date"])).days)
                if delta <= self.settings.duplicate_window_days:
                    possible = DuplicateHit(other["id"], other["filename"], f"Same supplier & amount within {delta} days")
        if exact is None and draft.partner_code and draft.invoice_number:
            try:
                for rec in self.accounting.ledger():
                    if rec["partner_code"] == draft.partner_code and rec["invoice_number"] == draft.invoice_number:
                        exact = DuplicateHit(rec["accounting_id"], rec["accounting_id"], "Already registered in accounting system")
                        break
            except Exception:
                pass
        return exact, possible

    @staticmethod
    def _derive_status(checks: list[Check]) -> tuple[Status, str | None]:
        by_id = {c.id: c for c in checks}
        if by_id.get("duplicate") and by_id["duplicate"].level == CheckLevel.fail:
            return Status.duplicate, by_id["duplicate"].message
        if by_id.get("partner") and by_id["partner"].level == CheckLevel.fail:
            return Status.blocked, by_id["partner"].message
        fails = [c for c in checks if c.level == CheckLevel.fail]
        if fails:
            return Status.needs_review, fails[0].message
        warns = [c for c in checks if c.level == CheckLevel.warn]
        if warns:
            return Status.needs_review, warns[0].message
        return Status.ready, None

    def update_draft(self, invoice_id: str, new_draft: Draft) -> Invoice:
        row = self.store.get_row(invoice_id)
        if not row:
            raise KeyError(invoice_id)
        if row["status"] == Status.registered.value:
            raise ValueError("Registered invoices cannot be edited")
        old = Draft.model_validate(_load(row["draft_json"])) if row["draft_json"] else Draft()
        changes = self._diff_draft(old, new_draft)
        match_method = row.get("match_method") or "none"
        if new_draft.partner_code != old.partner_code:
            match_method = "manual"
            partners, _, _ = self._ensure_master()
            partner = next((p for p in partners if p.partner_code == new_draft.partner_code), None)
            if partner:
                new_draft = new_draft.model_copy(update={"supplier_name": partner.name, "registration_number": partner.registration_no})

        self.store.update_invoice(invoice_id, draft_json=_dump(new_draft), match_method=match_method, api_error_json=None)
        if changes:
            self.store.log("user", "edited_draft", invoice_id, {"changes": changes})
        return self.reverify(invoice_id)

    @staticmethod
    def _diff_draft(old: Draft, new: Draft) -> dict[str, Any]:
        diff: dict[str, Any] = {}
        for field_name in ("partner_code", "invoice_number", "issue_date", "due_date", "subtotal", "tax_amount", "total_amount"):
            a, b = getattr(old, field_name), getattr(new, field_name)
            if a != b:
                diff[field_name] = {"from": a, "to": b}
        if old.lines != new.lines:
            diff["lines"] = {"from_count": len(old.lines), "to_count": len(new.lines)}
        return diff

    def resolve_annotation(self, invoice_id: str, index: int, action: str) -> Invoice:
        row = self.store.get_row(invoice_id)
        if not row or not row["draft_json"]:
            raise KeyError(invoice_id)
        annotations = [AnnotationState.model_validate(a) for a in (_load(row["annotations_json"]) or [])]
        if not 0 <= index < len(annotations):
            raise IndexError("Annotation index out of range")
        ann = annotations[index]
        draft = Draft.model_validate(_load(row["draft_json"]))

        if action == "apply":
            ann.resolution = "applied"
            if ann.affects_field and ann.suggested_value:
                ref_year = date.fromisoformat(draft.issue_date).year if draft.issue_date else None
                if ann.affects_field == "due_date":
                    parsed = parse_date(ann.suggested_value, reference_year=ref_year)
                    if parsed:
                        draft.due_date = parsed.isoformat()
                elif ann.affects_field == "issue_date":
                    parsed = parse_date(ann.suggested_value, reference_year=ref_year)
                    if parsed:
                        draft.issue_date = parsed.isoformat()
                elif ann.affects_field == "total_amount":
                    draft.total_amount = parse_amount(ann.suggested_value)
                elif ann.affects_field == "invoice_number":
                    draft.invoice_number = ann.suggested_value.strip()
        elif action == "dismiss":
            ann.resolution = "dismissed"
        else:
            raise ValueError("action must be 'apply' or 'dismiss'")

        self.store.update_invoice(invoice_id, draft_json=_dump(draft), annotations_json=_dump(annotations))
        self.store.log("user", f"annotation_{action}", invoice_id, {"text": ann.text, "field": ann.affects_field, "value": ann.suggested_value})
        return self.reverify(invoice_id)

    def hold(self, invoice_id: str, reason: str) -> Invoice:
        if not self.store.get_row(invoice_id):
            raise KeyError(invoice_id)
        self.store.update_invoice(invoice_id, status=Status.held.value, hold_reason=reason, reason=f"On hold: {reason}")
        self.store.log("user", "held", invoice_id, {"reason": reason})
        inv = self.store.get(invoice_id)
        assert inv
        self._emit(inv)
        return inv

    def release(self, invoice_id: str) -> Invoice:
        if not self.store.get_row(invoice_id):
            raise KeyError(invoice_id)
        self.store.update_invoice(invoice_id, status=Status.needs_review.value, hold_reason=None, reason=None)
        self.store.log("user", "released", invoice_id)
        return self.reverify(invoice_id)

    def reject(self, invoice_id: str, reason: str) -> Invoice:
        if not self.store.get_row(invoice_id):
            raise KeyError(invoice_id)
        self.store.update_invoice(invoice_id, status=Status.rejected.value, hold_reason=reason, reason=f"Rejected: {reason}")
        self.store.log("user", "rejected", invoice_id, {"reason": reason})
        inv = self.store.get(invoice_id)
        assert inv
        self._emit(inv)
        return inv

    def build_payload(self, invoice_id: str) -> dict[str, Any]:
        inv = self.store.get(invoice_id)
        if not inv or not inv.draft:
            raise KeyError(invoice_id)
        d = inv.draft
        return {
            "partner_code": d.partner_code,
            "invoice_number": d.invoice_number,
            "issue_date": d.issue_date,
            "due_date": d.due_date,
            "currency": d.currency,
            "lines": [line.model_dump() for line in d.lines],
            "subtotal": d.subtotal,
            "tax_amount": d.tax_amount,
            "total_amount": d.total_amount,
        }

    def register(self, invoice_id: str) -> Invoice:
        inv = self.store.get(invoice_id)
        if not inv or not inv.draft:
            raise KeyError(invoice_id)
        if inv.status == Status.registered:
            return inv
        failing = [c for c in inv.checks if c.level == CheckLevel.fail]
        if failing:
            raise ValueError(f"Cannot register while checks fail: {failing[0].label} — {failing[0].message}")

        payload = self.build_payload(invoice_id)
        outcome = self.accounting.register(payload)
        if outcome.ok and outcome.data:
            acc_id = outcome.data["accounting_id"]
            self.store.update_invoice(
                invoice_id,
                status=Status.registered.value,
                accounting_id=acc_id,
                reason=None,
                api_error_json=None,
            )
            self.store.log("user", "registered", invoice_id, {"accounting_id": acc_id})
        else:
            err = outcome.error or {"code": "API_ERROR", "message": f"HTTP {outcome.status_code}"}
            next_status = Status.duplicate if err.get("code") == "DUPLICATE_INVOICE" else Status.needs_review
            self.store.update_invoice(
                invoice_id,
                status=next_status.value,
                reason=f"API {err.get('code')}: {err.get('message')}",
                api_error_json=_dump(err),
            )
            self.store.log("system", "registration_failed", invoice_id, {"error": err})
        updated = self.store.get(invoice_id)
        assert updated
        self._emit(updated)
        return updated

    def register_ready(self) -> dict[str, list[Invoice]]:
        registered: list[Invoice] = []
        failed: list[Invoice] = []
        rows = [r for r in self.store.list_rows(Status.ready.value)]
        rows.reverse()
        for row in rows:
            inv = self.register(row["id"])
            if inv.status == Status.registered:
                registered.append(inv)
            else:
                failed.append(inv)
        return {"registered": registered, "failed": failed}

    def partners_view(self) -> dict[str, Any]:
        partners, _ = self.refresh_master()
        requests_by_key: dict[str, dict[str, Any]] = {}
        for row in self.store.list_rows(Status.blocked.value):
            raw = _load(row["raw_json"]) or {}
            draft = _load(row["draft_json"]) or {}
            name = draft.get("supplier_name") or raw.get("supplier_name") or "Unknown supplier"
            reg = draft.get("registration_number") or raw.get("supplier_registration_number")
            key = reg or name
            entry = requests_by_key.setdefault(key, {
                "supplier_name": name,
                "registration_number": reg,
                "address": raw.get("supplier_address"),
                "invoice_ids": [],
            })
            entry["invoice_ids"].append(row["id"])
        return {
            "partners": [
                {"partner_code": p.partner_code, "name": p.name, "aliases": list(p.aliases), "registration_no": p.registration_no}
                for p in partners
            ],
            "requests": list(requests_by_key.values()),
        }

    def refresh_partners_and_retry(self) -> dict[str, Any]:
        partners, _, rate_to_code = self._ensure_master()
        self.refresh_master()
        for row in self.store.list_rows(Status.blocked.value):
            if row["raw_json"]:
                raw = RawExtraction.model_validate(_load(row["raw_json"]))
                norm = normalize_extraction(raw, self._partners, rate_to_code)
                if norm.match.partner:
                    draft = Draft.model_validate(_load(row["draft_json"]))
                    draft.partner_code = norm.match.partner.partner_code
                    self.store.update_invoice(row["id"], draft_json=_dump(draft), match_method=norm.match.method)
            self.reverify(row["id"])
        self.store.log("user", "refreshed_partners")
        return self.partners_view()

    def ledger_view(self) -> dict[str, Any]:
        remote = self.accounting.ledger()
        remote_ids = {r["accounting_id"] for r in remote}
        unmatched = [
            r["id"]
            for r in self.store.list_rows(Status.registered.value)
            if r["accounting_id"] and r["accounting_id"] not in remote_ids
        ]
        return {"invoices": remote, "unmatched_local": unmatched}

    def delete_invoice(self, invoice_id: str) -> bool:
        row = self.store.get_row(invoice_id)
        if not row:
            return False
        Path(row["file_path"]).unlink(missing_ok=True)
        ok = self.store.delete_invoice(invoice_id)
        self.events.publish({"type": "reset"})
        return ok

    def page_png(self, invoice_id: str, page: int) -> bytes:
        row = self.store.get_row(invoice_id)
        if not row:
            raise KeyError(invoice_id)
        return render_page(Path(row["file_path"]), page)

    def file_path(self, invoice_id: str) -> tuple[Path, str, str]:
        row = self.store.get_row(invoice_id)
        if not row:
            raise KeyError(invoice_id)
        return Path(row["file_path"]), row["mime_type"], row["filename"]

    def reset(self) -> None:
        self.store.clear()
        shutil.rmtree(self.settings.uploads_dir, ignore_errors=True)
        self.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.accounting.reset()
        except Exception:
            pass
        self.store.log("user", "reset_workspace")
        self.events.publish({"type": "reset"})

    def _summary(self, invoice_id: str) -> InvoiceSummary:
        inv = self.store.get(invoice_id)
        assert inv
        return InvoiceSummary(**{k: getattr(inv, k) for k in InvoiceSummary.model_fields})

    def _emit(self, inv: InvoiceSummary) -> None:
        summary = InvoiceSummary(**{k: getattr(inv, k) for k in InvoiceSummary.model_fields})
        self.events.publish({"type": "invoice", "invoice": json.loads(summary.model_dump_json())})
