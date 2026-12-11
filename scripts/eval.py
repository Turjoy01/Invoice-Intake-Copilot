"""Compare live/cached extractions against hand-verified golden fixtures."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings
from backend.app.extraction.documents import load_document
from backend.app.extraction.extractors import build_extractor
from backend.app.schemas import RawExtraction
from backend.app.verification.normalize import normalize_extraction
from backend.app.verification.partners import Partner

PARTNERS = [
    Partner("P-1001", "株式会社山田製作所", "T1010001000101", ("ヤマダ製作所", "山田製作所")),
    Partner("P-1002", "有限会社佐藤商店", "T2020002000202", ("佐藤商店",)),
    Partner("P-1003", "東京フーズ株式会社", "T3030003000303", ("東京フーズ",)),
    Partner("P-1004", "大阪機械工業株式会社", "T4040004000404", ("大阪機械", "大阪機械工業")),
    Partner("P-1005", "みらいITソリューションズ株式会社", "T5050005000505", ("みらいIT", "みらいITソリューションズ")),
]
RATE_TO_CODE = {0.10: "T10", 0.08: "T08"}
FIELDS = ("partner_code", "invoice_number", "issue_date", "due_date", "subtotal", "tax_amount", "total_amount")


def main() -> None:
    settings = get_settings()
    extractor = build_extractor(settings)
    print(f"Evaluator mode: {extractor.name} ({extractor.model or 'recorded'})\n")
    matched = total = 0
    for golden_path in sorted(settings.golden_dir.glob("*.json")):
        fixture = json.loads(golden_path.read_text(encoding="utf-8"))
        src = settings.samples_dir / fixture["source_file"]
        sha = hashlib.sha256(src.read_bytes()).hexdigest()
        expected = normalize_extraction(RawExtraction.model_validate(fixture["extraction"]), PARTNERS, RATE_TO_CODE).draft
        actual_res = extractor.extract(load_document(src), sha)
        actual = normalize_extraction(actual_res.raw, PARTNERS, RATE_TO_CODE).draft

        diffs = [f for f in FIELDS if getattr(expected, f) != getattr(actual, f)]
        if len(expected.lines) != len(actual.lines):
            diffs.append(f"lines({len(actual.lines)}!={len(expected.lines)})")
        field_hits = len(FIELDS) + 1 - len(diffs)
        matched += field_hits
        total += len(FIELDS) + 1
        status = "OK" if not diffs else f"DIFF: {', '.join(diffs)}"
        print(f"  {fixture['source_file']:16s}  [{actual_res.source:22s}]  {status}")

    print(f"\nField accuracy: {matched}/{total} ({matched / total * 100:.1f}%)")


if __name__ == "__main__":
    main()
