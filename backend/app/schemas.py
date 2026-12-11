from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class RawLine(BaseModel):
    description: str
    quantity: str | None = None
    unit: str | None = None
    unit_price: str | None = None
    tax_rate: str | None = None
    amount: str


class RawTaxBracket(BaseModel):
    rate: str
    base: str | None = None
    tax: str


class Annotation(BaseModel):
    text: str
    kind: Literal["handwriting", "stamp", "note"]
    affects_field: Literal["due_date", "issue_date", "total_amount", "bank_account", "invoice_number", "other"] | None = None
    interpretation: str | None = None
    suggested_value: str | None = None


class RawExtraction(BaseModel):
    """Values exactly as printed. Parsing and arithmetic happen in code, never in the model."""

    is_invoice: bool = True
    supplier_name: str | None = None
    supplier_registration_number: str | None = None
    supplier_address: str | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    currency: str | None = "JPY"
    lines: list[RawLine] = Field(default_factory=list)
    subtotal: str | None = None
    tax_brackets: list[RawTaxBracket] = Field(default_factory=list)
    total: str | None = None
    header_total: str | None = None
    annotations: list[Annotation] = Field(default_factory=list)
    low_confidence_fields: list[str] = Field(default_factory=list)


class Line(BaseModel):
    description: str
    quantity: int | None = None
    unit: str
    unit_price: int | None = None
    amount: int
    tax_code: str = "T10"


class Draft(BaseModel):
    partner_code: str | None = None
    supplier_name: str | None = None
    registration_number: str | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    currency: str = "JPY"
    lines: list[Line] = Field(default_factory=list)
    subtotal: int | None = None
    tax_amount: int | None = None
    total_amount: int | None = None


class Printed(BaseModel):
    subtotal: int | None = None
    tax_by_code: dict[str, int] = Field(default_factory=dict)
    total: int | None = None
    header_total: int | None = None
    issue_date: str | None = None
    due_date: str | None = None


class CheckLevel(str, Enum):
    passed = "pass"
    info = "info"
    warn = "warn"
    fail = "fail"


class Check(BaseModel):
    id: str
    label: str
    level: CheckLevel
    message: str
    fields: list[str] = Field(default_factory=list)


class Status(str, Enum):
    queued = "queued"
    processing = "processing"
    ready = "ready"
    needs_review = "needs_review"
    blocked = "blocked"
    duplicate = "duplicate"
    held = "held"
    rejected = "rejected"
    registered = "registered"
    error = "error"


class AnnotationState(Annotation):
    resolution: Literal["applied", "dismissed"] | None = None


class InvoiceSummary(BaseModel):
    id: str
    filename: str
    mime_type: str
    page_count: int
    status: Status
    reason: str | None = None
    supplier_name: str | None = None
    partner_code: str | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    total_amount: int | None = None
    checks_passed: int = 0
    checks_total: int = 0
    extractor: str | None = None
    accounting_id: str | None = None
    created_at: datetime
    updated_at: datetime


class Invoice(InvoiceSummary):
    sha256: str
    draft: Draft | None = None
    printed: Printed | None = None
    raw: RawExtraction | None = None
    checks: list[Check] = Field(default_factory=list)
    annotations: list[AnnotationState] = Field(default_factory=list)
    has_text_layer: bool = False
    hold_reason: str | None = None
    api_error: dict | None = None
    duplicate_of: str | None = None
    usage: dict | None = None


class ActivityEntry(BaseModel):
    id: int
    invoice_id: str | None
    at: datetime
    actor: str
    action: str
    detail: dict | None = None
