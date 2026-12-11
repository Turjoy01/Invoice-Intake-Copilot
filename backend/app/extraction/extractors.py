import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..config import Settings
from ..schemas import RawExtraction
from .documents import Document
from .prompt import INSTRUCTIONS

log = logging.getLogger(__name__)

PRICE_PER_MILLION = {"gemini-2.5-flash": (0.30, 2.50), "gemini-2.5-flash-lite": (0.10, 0.40), "gemini-2.5-pro": (1.25, 10.0)}


class ExtractionUnavailable(RuntimeError):
    pass


@dataclass
class ExtractionResult:
    raw: RawExtraction
    source: str
    usage: dict = field(default_factory=dict)


class Extractor(Protocol):
    name: str
    model: str | None

    def extract(self, document: Document, sha256: str, force: bool = False) -> ExtractionResult: ...


class RecordedExtractions:
    """Recorded live responses (cache) first, then hand-verified golden fixtures."""

    def __init__(self, cache_dir: Path, golden_dir: Path):
        self.cache_dir = cache_dir
        self.golden = {}
        for path in sorted(golden_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.golden[data["sha256"]] = data
        cache_dir.mkdir(parents=True, exist_ok=True)

    def get(self, sha256: str) -> ExtractionResult | None:
        cached = self.cache_dir / f"{sha256}.json"
        if cached.exists():
            data = json.loads(cached.read_text(encoding="utf-8"))
            return ExtractionResult(RawExtraction.model_validate(data["extraction"]), f"cache:{data['model']}", data.get("usage", {}))
        if sha256 in self.golden:
            return ExtractionResult(RawExtraction.model_validate(self.golden[sha256]["extraction"]), "golden")
        return None

    def put(self, sha256: str, model: str, result: ExtractionResult) -> None:
        payload = {"model": model, "usage": result.usage, "extraction": result.raw.model_dump()}
        (self.cache_dir / f"{sha256}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class ReplayExtractor:
    name = "replay"
    model = None

    def __init__(self, records: RecordedExtractions):
        self.records = records

    def extract(self, document: Document, sha256: str, force: bool = False) -> ExtractionResult:
        result = self.records.get(sha256)
        if result is None:
            raise ExtractionUnavailable("No live AI configured for new documents. Set GEMINI_API_KEY in .env and re-extract.")
        return result


class GeminiExtractor:
    name = "gemini"

    def __init__(self, api_key: str, model: str, records: RecordedExtractions, attempts: int = 4):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.records = records
        self.attempts = attempts

    def extract(self, document: Document, sha256: str, force: bool = False) -> ExtractionResult:
        if not force and (hit := self.records.get(sha256)) and hit.source.startswith("cache:"):
            return hit
        result = self._call(document)
        self.records.put(sha256, self.model, result)
        return result

    def _call(self, document: Document) -> ExtractionResult:
        from google.genai import errors, types

        contents: list = [types.Part.from_bytes(data=data, mime_type=mime) for data, mime in document.ai_parts()]
        if document.text_layer:
            contents.append(f"Embedded PDF text layer (authoritative for characters, not for layout):\n{document.text_layer}")
        contents.append("Extract this invoice.")
        config = types.GenerateContentConfig(
            system_instruction=INSTRUCTIONS,
            response_mime_type="application/json",
            response_json_schema=RawExtraction.model_json_schema(),
            temperature=0,
        )
        for attempt in range(1, self.attempts + 1):
            try:
                started = time.perf_counter()
                response = self.client.models.generate_content(model=self.model, contents=contents, config=config)
                return ExtractionResult(RawExtraction.model_validate_json(response.text), f"gemini:{self.model}",
                                        self._usage(response, time.perf_counter() - started))
            except errors.APIError as exc:
                if exc.code not in {429, 500, 502, 503, 504} or attempt == self.attempts:
                    raise
                log.warning("Gemini %s, retrying (%s/%s)", exc.code, attempt, self.attempts)
                time.sleep(2 ** attempt)
        raise AssertionError("unreachable")

    def _usage(self, response, seconds: float) -> dict:
        meta = response.usage_metadata
        tokens_in = meta.prompt_token_count or 0
        tokens_out = (meta.candidates_token_count or 0) + (getattr(meta, "thoughts_token_count", 0) or 0)
        price_in, price_out = PRICE_PER_MILLION.get(self.model, PRICE_PER_MILLION["gemini-2.5-flash"])
        return {"input_tokens": tokens_in, "output_tokens": tokens_out, "seconds": round(seconds, 2),
                "cost_usd": round((tokens_in * price_in + tokens_out * price_out) / 1e6, 6)}


def build_extractor(settings: Settings) -> Extractor:
    records = RecordedExtractions(settings.cache_dir, settings.golden_dir)
    if settings.gemini_api_key:
        return GeminiExtractor(settings.gemini_api_key, settings.gemini_model, records)
    return ReplayExtractor(records)
