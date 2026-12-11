import json
from datetime import date
from pathlib import Path

import pytest

from backend.app.schemas import AnnotationState, CheckLevel, RawExtraction
from backend.app.verification.checks import Context, DuplicateHit, run_checks
from backend.app.verification.normalize import normalize_extraction
from backend.app.verification.parsing import parse_amount, parse_date, parse_rate
from backend.app.verification.partners import Partner, match_partner

PARTNERS = [
    Partner("P-1001", "株式会社山田製作所", "T1010001000101", ("ヤマダ製作所", "山田製作所")),
    Partner("P-1002", "有限会社佐藤商店", "T2020002000202", ("佐藤商店",)),
    Partner("P-1003", "東京フーズ株式会社", "T3030003000303", ("東京フーズ",)),
    Partner("P-1004", "大阪機械工業株式会社", "T4040004000404", ("大阪機械", "大阪機械工業")),
    Partner("P-1005", "みらいITソリューションズ株式会社", "T5050005000505", ("みらいIT", "みらいITソリューションズ")),
]
RATES = {"T10": 0.10, "T08": 0.08}
RATE_TO_CODE = {0.10: "T10", 0.08: "T08"}
GOLDEN_DIR = Path(__file__).resolve().parents[2] / "data" / "golden"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("¥240,900", 240900),
        ("△30,000", -30000),
        ("▲1,200", -1200),
        ("(5,000)", -5000),
        ("1,560,988", 1560988),
        ("-", None),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize(
    ("raw", "ref_year", "expected"),
    [
        ("2026年1月7日", None, date(2026, 1, 7)),
        ("2026/01/18", None, date(2026, 1, 18)),
        ("令和8年2月5日", None, date(2026, 2, 5)),
        ("R8.3.31", None, date(2026, 3, 31)),
        ("3/15", 2026, date(2026, 3, 15)),
    ],
)
def test_parse_date(raw, ref_year, expected):
    assert parse_date(raw, ref_year) == expected


def test_parse_rate():
    assert parse_rate("8%") == 0.08
    assert parse_rate("10%") == 0.10
    assert parse_rate("軽減税率") == 0.08


def test_partner_matching():
    assert match_partner("ヤマダ製作所", "T1010001000101", PARTNERS).partner.partner_code == "P-1001"
    assert match_partner("ヤマダ製作所", None, PARTNERS).partner.partner_code == "P-1001"
    assert match_partner("新星ロジスティクス株式会社", "T9090009000909", PARTNERS).partner is None


def _run_golden(name: str, dup: DuplicateHit | None = None):
    payload = json.loads((GOLDEN_DIR / f"{name}.json").read_text(encoding="utf-8"))
    raw = RawExtraction.model_validate(payload["extraction"])
    norm = normalize_extraction(raw, PARTNERS, RATE_TO_CODE)
    ctx = Context(
        tax_rates=RATES,
        partner_codes={p.partner_code for p in PARTNERS},
        match_method=norm.match.method,
        is_invoice=raw.is_invoice,
        duplicate=dup,
        annotations=[AnnotationState(**a.model_dump()) for a in raw.annotations],
        low_confidence_fields=raw.low_confidence_fields,
        today=date(2026, 12, 8),
    )
    checks = {c.id: c for c in [*norm.issues, *run_checks(norm.draft, norm.printed, ctx)]}
    return norm, checks


@pytest.mark.parametrize("name", ["invoice_01", "invoice_02", "invoice_03", "invoice_04", "invoice_05", "invoice_06", "invoice_11", "invoice_12"])
def test_clean_invoices_pass_all_checks(name):
    norm, checks = _run_golden(name)
    assert all(c.level in (CheckLevel.passed, CheckLevel.info) for c in checks.values()), checks
    assert norm.draft.partner_code is not None


def test_invoice_08_flags_handwriting_for_review():
    _, checks = _run_golden("invoice_08")
    assert checks["annotations"].level == CheckLevel.warn
    assert checks["confidence"].level == CheckLevel.warn
    assert all(c.level != CheckLevel.fail for c in checks.values())


def test_invoice_09_catches_supplier_math_error():
    _, checks = _run_golden("invoice_09")
    assert checks["total"].level == CheckLevel.fail
    assert "147,496" in checks["total"].message and "147,497" in checks["total"].message


def test_invoice_10_flags_unknown_partner():
    norm, checks = _run_golden("invoice_10")
    assert norm.draft.partner_code is None
    assert checks["partner"].level == CheckLevel.fail


def test_invoice_07_duplicate_is_blocked():
    _, checks = _run_golden("invoice_07", dup=DuplicateHit("inv1", "invoice_01.pdf", "Same supplier & invoice number"))
    assert checks["duplicate"].level == CheckLevel.fail
