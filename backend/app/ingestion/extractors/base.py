"""Format dispatcher for document extraction (extensible for XLSX in future versions)."""

from __future__ import annotations

from app.core.exceptions import ValidationError
from app.ingestion.extractors.docx_extractor import extract_docx
from app.ingestion.extractors.pdf_extractor import extract_pdf
from app.ingestion.extractors.text_extractor import extract_text
from app.ingestion.schemas import ExtractedDocument


def extract_document_content(
    *,
    extension: str,
    content: bytes,
    enable_ocr: bool = True,
    ocr_languages: str = "spa+eng",
) -> ExtractedDocument:
    ext = extension.lower().strip(".")
    if ext == "pdf":
        return extract_pdf(content, enable_ocr=enable_ocr, ocr_languages=ocr_languages)
    if ext == "docx":
        return extract_docx(content)
    if ext in ("txt", "md"):
        return extract_text(content, extension=ext)
    raise ValidationError(f"No extractor registered for format '.{ext}'.")
