import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from ..schemas import AnnotationState, Check, CheckLevel, Draft, Printed
from .parsing import normalize

PASS, INFO, WARN, FAIL = CheckLevel.passed, CheckLevel.info, CheckLevel.warn, CheckLevel.fail


@dataclass
class DuplicateHit:
    invoice_id: str
    filename: str
    reason: str


@dataclass
class Context:
    tax_rates: dict[str, float]
    partner_codes: set[str]
    match_method: str = "none"
    is_invoice: bool = True
    duplicate: DuplicateHit | None = None
    possible_duplicate: DuplicateHit | None = None
    annotations: list[AnnotationState] = field(default_factory=list)
    low_confidence_fields: list[str] = field(default_factory=list)
    text_layer: str | None = None
    today: date = field(default_factory=date.today)


def yen(value: int | None) -> str:
    return "—" if value is None else f"¥{value:,}"


def tax_by_code(draft: Draft, rates: dict[str, float]) -> dict[str, int]:
    bases: dict[str, int] = defaultdict(int)
    for line in draft.lines:
        bases[line.tax_code] += line.amount
    return {code: math.floor(base * rates[code]) for code, base in bases.items() if code in rates}


def _check(id_: str, label: str, level: CheckLevel, message: str, *fields: str) -> Check:
    return Check(id=id_, label=label, level=level, message=message, fields=list(fields))


def _document(d: Draft, ctx: Context) -> Check:
    if not ctx.is_invoice:
        return _check("document", "Is an invoice", FAIL, "The AI does not think this document is an invoice.")
    return _check("document", "Is an invoice", PASS, "Recognised as a supplier invoice.")


def _required(d: Draft, ctx: Context) -> Check:
    missing = [name for name in ("invoice_number", "issue_date", "due_date", "subtotal", "tax_amount", "total_amount")
               if getattr(d, name) in (None, "")]
    if not d.lines:
        missing.append("lines")
    if d.currency != "JPY":
        return _check("required", "Required fields", FAIL, f"Currency {d.currency} is not supported (JPY only).", "currency")
    if missing:
        return _check("required", "Required fields", FAIL, f"Missing: {', '.join(missing)}.", *missing)
    return _check("required", "Required fields", PASS, "Invoice number, dates, lines and totals are present.")


def _partner(d: Draft, ctx: Context) -> Check:
    if d.partner_code in ctx.partner_codes:
        how = {"registration_number": "registration number", "name": "name / alias",
               "fuzzy_name": "approximate name", "manual": "manual selection"}.get(ctx.match_method, ctx.match_method)
        level = WARN if ctx.match_method in {"fuzzy_name", "registration_conflict"} else PASS
        return _check("partner", "Supplier in master", level, f"Matched {d.partner_code} by {how}.", "partner_code")
    who = d.supplier_name or "Unknown supplier"
    reg = f" ({d.registration_number})" if d.registration_number else ""
    return _check("partner", "Supplier in master", FAIL,
                  f"{who}{reg} is not in the accounting partner master. Ask accounting to add it, then retry.", "partner_code")


def _line_math(d: Draft, ctx: Context) -> Check:
    bad = [f"line {i + 1}: {l.quantity} × {l.unit_price:,} = {l.quantity * l.unit_price:,}, printed {l.amount:,}"
           for i, l in enumerate(d.lines)
           if l.quantity is not None and l.unit_price is not None and l.quantity * l.unit_price != l.amount]
    if bad:
        return _check("line_math", "Quantity × unit price", FAIL, "; ".join(bad), "lines")
    return _check("line_math", "Quantity × unit price", PASS, "Every priced line multiplies out.")


def _subtotal(d: Draft, ctx: Context) -> Check:
    expected = sum(l.amount for l in d.lines)
    if d.subtotal != expected:
        return _check("subtotal", "Lines add up to subtotal", FAIL,
                      f"Lines sum to {yen(expected)} but subtotal is {yen(d.subtotal)}. A line may be missing or misread.", "subtotal", "lines")
    return _check("subtotal", "Lines add up to subtotal", PASS, f"{len(d.lines)} lines sum to {yen(expected)}.")


def _tax(d: Draft, ctx: Context) -> Check:
    unknown = sorted({l.tax_code for l in d.lines} - ctx.tax_rates.keys())
    if unknown:
        return _check("tax", "Consumption tax", FAIL, f"Unsupported tax code(s): {', '.join(unknown)}.", "lines")
    by_code = tax_by_code(d, ctx.tax_rates)
    expected = sum(by_code.values())
    detail = ", ".join(f"{code} {yen(v)}" for code, v in sorted(by_code.items()))
    if d.tax_amount != expected:
        return _check("tax", "Consumption tax", FAIL,
                      f"Tax per rate (rounded down) is {yen(expected)} ({detail}) but invoice says {yen(d.tax_amount)}.", "tax_amount")
    return _check("tax", "Consumption tax", PASS, f"Matches per-rate calculation: {detail}.")


def _total(d: Draft, ctx: Context, printed: Printed) -> Check:
    if d.subtotal is None or d.tax_amount is None:
        return _check("total", "Total amount", FAIL, "Cannot verify total without subtotal and tax.", "total_amount")
    expected = d.subtotal + d.tax_amount
    if d.total_amount == expected:
        return _check("total", "Total amount", PASS, f"Subtotal + tax = {yen(expected)}.")
    message = f"Subtotal + tax = {yen(expected)} but total is {yen(d.total_amount)} (Δ {d.total_amount - expected:+,})."
    if d.total_amount is not None and d.total_amount == printed.total:
        message += " The supplier's printed figures are inconsistent. Request a corrected invoice rather than changing the amount."
    return _check("total", "Total amount", FAIL, message, "total_amount")


def _printed(d: Draft, ctx: Context, printed: Printed) -> Check:
    if printed.header_total is not None and printed.total is not None and printed.header_total != printed.total:
        return _check("printed", "Matches printed document", WARN,
                      f"Header amount {yen(printed.header_total)} differs from the table total {yen(printed.total)}.", "total_amount")
    edits = [label for label, ours, theirs in (("subtotal", d.subtotal, printed.subtotal),
                                               ("total", d.total_amount, printed.total or printed.header_total))
             if theirs is not None and ours != theirs]
    if edits:
        return _check("printed", "Matches printed document", INFO,
                      f"Edited by a reviewer: {', '.join(edits)} now differ from the printed document.", *edits)
    return _check("printed", "Matches printed document", PASS, "Header amount, totals and tax match what is printed.")


def _dates(d: Draft, ctx: Context) -> Check:
    if not d.issue_date or not d.due_date:
        return _check("dates", "Dates", FAIL, "Issue and due date are required.", "issue_date", "due_date")
    issue, due = date.fromisoformat(d.issue_date), date.fromisoformat(d.due_date)
    if due < issue:
        return _check("dates", "Dates", FAIL, f"Due date {due} is before issue date {issue}.", "due_date")
    if issue > ctx.today:
        return _check("dates", "Dates", WARN, f"Issue date {issue} is in the future.", "issue_date")
    if (due - issue).days > 180:
        return _check("dates", "Dates", WARN, f"Payment term is unusually long ({(due - issue).days} days).", "due_date")
    return _check("dates", "Dates", PASS, f"Issued {issue}, due {due} ({(due - issue).days} days).")


def _duplicate(d: Draft, ctx: Context) -> Check:
    if ctx.duplicate:
        return _check("duplicate", "Not a duplicate", FAIL,
                      f"{ctx.duplicate.reason} ({ctx.duplicate.filename}). Registering it again would pay twice.", "invoice_number")
    if ctx.possible_duplicate:
        return _check("duplicate", "Not a duplicate", WARN,
                      f"Possible duplicate: {ctx.possible_duplicate.reason} ({ctx.possible_duplicate.filename}).", "invoice_number")
    return _check("duplicate", "Not a duplicate", PASS, "No earlier invoice with this number, file or amount.")


def _annotations(d: Draft, ctx: Context) -> Check:
    relevant = [a for a in ctx.annotations if a.affects_field]
    open_ = [a for a in relevant if not a.resolution]
    if open_:
        notes = "; ".join(f"“{a.text}”" + (f" → {a.interpretation}" if a.interpretation else "") for a in open_)
        return _check("annotations", "Handwritten changes", WARN,
                      f"Handwriting may change {', '.join(sorted({a.affects_field for a in open_}))}: {notes}. Confirm before registering.",
                      *{a.affects_field for a in open_})
    if relevant:
        return _check("annotations", "Handwritten changes", PASS, "All handwritten changes were reviewed.")
    if ctx.annotations:
        return _check("annotations", "Handwritten changes", INFO,
                      f"Stamps/notes found that do not affect any field: {', '.join(a.text for a in ctx.annotations)}.")
    return _check("annotations", "Handwritten changes", PASS, "No handwriting or stamps affecting fields.")


def _confidence(d: Draft, ctx: Context) -> Check:
    if ctx.low_confidence_fields:
        return _check("confidence", "AI confidence", WARN,
                      f"The AI was unsure about: {', '.join(ctx.low_confidence_fields)}.", *ctx.low_confidence_fields)
    return _check("confidence", "AI confidence", PASS, "The AI reported no uncertain fields.")


def _text_layer(d: Draft, ctx: Context, printed: Printed) -> Check | None:
    if not ctx.text_layer:
        return None
    text = normalize(ctx.text_layer).replace(",", "")
    values = {abs(v) for v in (printed.subtotal, printed.total, *printed.tax_by_code.values()) if v is not None}
    values |= {abs(l.amount) for l in d.lines}
    missing = sorted(v for v in values if str(v) not in text)
    if missing:
        return _check("text_layer", "Cross-check with PDF text", FAIL,
                      f"Not found in the PDF's text layer: {', '.join(f'{v:,}' for v in missing)}.", "lines")
    return _check("text_layer", "Cross-check with PDF text", PASS, f"All {len(values)} amounts appear in the PDF's embedded text.")


def run_checks(draft: Draft, printed: Printed, ctx: Context) -> list[Check]:
    checks = [
        _document(draft, ctx), _required(draft, ctx), _partner(draft, ctx), _duplicate(draft, ctx),
        _line_math(draft, ctx), _subtotal(draft, ctx), _tax(draft, ctx), _total(draft, ctx, printed),
        _printed(draft, ctx, printed), _dates(draft, ctx), _annotations(draft, ctx), _confidence(draft, ctx), _text_layer(draft, ctx, printed),
    ]
    return [c for c in checks if c is not None]
