from dataclasses import dataclass
from pathlib import Path

import pymupdf

NATIVE_IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
CONVERTIBLE_TYPES = {".tif", ".tiff", ".bmp", ".gif"}
SUPPORTED_SUFFIXES = {".pdf", *NATIVE_IMAGE_TYPES, *CONVERTIBLE_TYPES}
MIN_TEXT_LAYER_CHARS = 30


class UnsupportedDocument(ValueError):
    pass


@dataclass(frozen=True)
class Document:
    path: Path
    mime_type: str
    page_count: int
    text_layer: str | None

    def ai_parts(self) -> list[tuple[bytes, str]]:
        if self.mime_type in {"application/pdf", *NATIVE_IMAGE_TYPES.values()}:
            return [(self.path.read_bytes(), self.mime_type)]
        return [(render_page(self.path, n), "image/png") for n in range(1, self.page_count + 1)]


def load_document(path: Path) -> Document:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise UnsupportedDocument(f"Unsupported file type {suffix or '(none)'}. Use PDF, JPG, PNG, WEBP or TIFF.")
    try:
        with pymupdf.open(path) as doc:
            text = "\n".join(page.get_text() for page in doc) if suffix == ".pdf" else ""
            page_count = doc.page_count
    except Exception as exc:
        raise UnsupportedDocument(f"File could not be opened: {exc}") from exc
    if page_count == 0:
        raise UnsupportedDocument("The document has no pages.")
    mime = "application/pdf" if suffix == ".pdf" else NATIVE_IMAGE_TYPES.get(suffix, "image/tiff")
    return Document(path, mime, page_count, text if len(text.strip()) >= MIN_TEXT_LAYER_CHARS else None)


def render_page(path: Path, page: int, dpi: int = 144) -> bytes:
    with pymupdf.open(path) as doc:
        if not 1 <= page <= doc.page_count:
            raise IndexError(page)
        return doc[page - 1].get_pixmap(dpi=dpi).tobytes("png")
