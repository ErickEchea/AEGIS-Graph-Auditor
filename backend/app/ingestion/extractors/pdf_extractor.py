"""PDF extractor using PyMuPDF (fitz) with heading/table preservation and optional Tesseract OCR."""

from __future__ import annotations

import io
import re
import shutil
import statistics

import fitz
from PIL import Image

from app.core.logging import get_logger
from app.ingestion.schemas import ExtractedBlock, ExtractedDocument, ExtractedPage

logger = get_logger(__name__)

_CLAUSE_HEADING_RE = re.compile(
    r"^(?:CL[ÁA]USULA|ART[ÍI]CULO|SECCI[ÓO]N|CAP[ÍI]TULO|ANEXO|SECTION|ARTICLE|CLAUSE)\b"
    r"|^(?:\d+(?:\.\d+){0,3})[\.\)]\s+[A-ZÁÉÍÓÚÑ]",
    re.IGNORECASE,
)


def _classify_block(text: str, *, is_large_font: bool, is_bold: bool) -> str:
    first_line = text.splitlines()[0].strip() if text else ""
    if _CLAUSE_HEADING_RE.match(first_line) and len(first_line) <= 180:
        return "clause"
    if (is_large_font or (is_bold and len(first_line) <= 100)) and len(text) <= 200:
        return "heading"
    if re.match(r"^(?:[-*•]\s+|\([a-z0-9]\)\s+)", first_line):
        return "list"
    return "paragraph"


def _run_tesseract_ocr(page: fitz.Page, *, languages: str) -> str | None:
    if shutil.which("tesseract") is None:
        return None
    try:
        import pytesseract

        pix = page.get_pixmap(dpi=220)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img, lang=languages)
        return text.strip()
    except Exception as exc:
        logger.warning("tesseract_ocr_page_failed", page=page.number + 1, error=str(exc))
        return None


def extract_pdf(
    content: bytes,
    *,
    enable_ocr: bool = True,
    ocr_languages: str = "spa+eng",
) -> ExtractedDocument:
    pages: list[ExtractedPage] = []
    unreadable_count = 0
    ocr_applied = False
    pdf_meta: dict = {}

    with fitz.open(stream=content, filetype="pdf") as doc:
        raw_meta = doc.metadata or {}
        pdf_meta = {
            "title": raw_meta.get("title") or "",
            "author": raw_meta.get("author") or "",
            "subject": raw_meta.get("subject") or "",
            "creation_date": raw_meta.get("creationDate") or "",
        }
        current_section = ""

        for idx in range(doc.page_count):
            page = doc[idx]
            page_num = idx + 1
            page_dict = page.get_text("dict", sort=True)
            font_sizes: list[float] = []
            for blk in page_dict.get("blocks", []):
                if blk.get("type") == 0:
                    for line in blk.get("lines", []):
                        for span in line.get("spans", []):
                            if span.get("text", "").strip():
                                font_sizes.append(float(span.get("size", 11.0)))

            median_size = statistics.median(font_sizes) if font_sizes else 11.0
            extracted_blocks: list[ExtractedBlock] = []
            page_text_parts: list[str] = []
            cursor = 0

            # Extract tables if PyMuPDF detects them cleanly
            table_texts: list[str] = []
            try:
                tables = page.find_tables()
                if tables and tables.tables:
                    for tbl in tables.tables:
                        rows = tbl.extract() or []
                        formatted_rows = [
                            " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
                            for row in rows
                            if any(cell and str(cell).strip() for cell in row)
                        ]
                        if formatted_rows:
                            table_texts.append("\n".join(formatted_rows))
            except Exception:
                table_texts = []

            for blk in page_dict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                lines_txt: list[str] = []
                max_size = 0.0
                bold_chars = 0
                total_chars = 0
                for line in blk.get("lines", []):
                    span_texts: list[str] = []
                    for span in line.get("spans", []):
                        st = span.get("text", "")
                        if st:
                            span_texts.append(st)
                            sz = float(span.get("size", 11.0))
                            max_size = max(max_size, sz)
                            total_chars += len(st.strip())
                            if int(span.get("flags", 0)) & 16:  # bold flag
                                bold_chars += len(st.strip())
                    joined_line = "".join(span_texts).strip()
                    if joined_line:
                        lines_txt.append(joined_line)

                block_text = "\n".join(lines_txt).strip()
                if not block_text:
                    continue

                is_large = max_size >= (median_size * 1.18)
                is_bold = total_chars > 0 and (bold_chars / total_chars) >= 0.7
                btype = _classify_block(block_text, is_large_font=is_large, is_bold=is_bold)
                if btype in ("heading", "clause"):
                    current_section = block_text.splitlines()[0][:160]

                start = cursor
                end = start + len(block_text)
                cursor = end + 2
                page_text_parts.append(block_text)
                extracted_blocks.append(
                    ExtractedBlock(
                        block_type=btype,
                        text=block_text,
                        page_number=page_num,
                        char_start=start,
                        char_end=end,
                        section_title=current_section or None,
                    )
                )

            # Append extracted table markdown representation if not already verbatim in text
            joined_plain = "\n\n".join(page_text_parts)
            for ttxt in table_texts:
                first_row = ttxt.splitlines()[0][:40] if ttxt else ""
                if first_row and first_row not in joined_plain:
                    start = cursor
                    end = start + len(ttxt)
                    cursor = end + 2
                    page_text_parts.append(ttxt)
                    extracted_blocks.append(
                        ExtractedBlock(
                            block_type="table",
                            text=ttxt,
                            page_number=page_num,
                            char_start=start,
                            char_end=end,
                            section_title=current_section or None,
                        )
                    )

            raw_page_text = "\n\n".join(page_text_parts).strip()
            has_images = len(page.get_images(full=False)) > 0

            # Scanned or unreadable page detection + OCR fallback
            if len(raw_page_text) < 25 and has_images:
                ocr_text = (
                    _run_tesseract_ocr(page, languages=ocr_languages) if enable_ocr else None
                )
                if ocr_text and len(ocr_text.strip()) >= 15:
                    ocr_applied = True
                    pages.append(
                        ExtractedPage(
                            page_number=page_num,
                            raw_text=ocr_text,
                            blocks=[
                                ExtractedBlock(
                                    block_type="paragraph",
                                    text=ocr_text,
                                    page_number=page_num,
                                    char_start=0,
                                    char_end=len(ocr_text),
                                    section_title=current_section or None,
                                )
                            ],
                            readable=True,
                            ocr_used=True,
                        )
                    )
                else:
                    unreadable_count += 1
                    reason = (
                        "tesseract_unavailable"
                        if shutil.which("tesseract") is None
                        else "ocr_empty_or_unreadable"
                    )
                    pages.append(
                        ExtractedPage(
                            page_number=page_num,
                            raw_text=raw_page_text,
                            blocks=extracted_blocks,
                            readable=False,
                            ocr_used=False,
                            unreadable_reason=reason,
                        )
                    )
                continue

            if len(raw_page_text) == 0 and not has_images:
                # Blank separator page is recorded cleanly without fabricating text
                pages.append(
                    ExtractedPage(
                        page_number=page_num,
                        raw_text="",
                        blocks=[],
                        readable=True,
                        ocr_used=False,
                    )
                )
            else:
                pages.append(
                    ExtractedPage(
                        page_number=page_num,
                        raw_text=raw_page_text,
                        blocks=extracted_blocks,
                        readable=True,
                        ocr_used=False,
                    )
                )

    return ExtractedDocument(
        extension="pdf",
        page_count=len(pages),
        unreadable_pages_count=unreadable_count,
        ocr_applied=ocr_applied,
        pages=pages,
        metadata=pdf_meta,
    )
