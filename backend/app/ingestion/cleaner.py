"""Text cleaning and normalization preserving dates, monetary values, and legal meaning."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from app.ingestion.schemas import ExtractedBlock, ExtractedDocument, ExtractedPage

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]")
_SOFT_HYPHEN_RE = re.compile(r"\u00ad")
_LINE_BREAK_HYPHEN_RE = re.compile(r"([A-Za-zÁÉÍÓÚáéíóúñÑ])-\n([a-záčéíóúñ])")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def clean_text_preserve_meaning(text: str) -> str:
    """Removes corruption and whitespace noise without altering dates, numbers, or terms."""
    normalized = unicodedata.normalize("NFC", text)
    normalized = _CONTROL_CHARS_RE.sub("", normalized)
    normalized = _SOFT_HYPHEN_RE.sub("", normalized)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = _LINE_BREAK_HYPHEN_RE.sub(r"\1\2", normalized)
    normalized = _MULTI_SPACE_RE.sub(" ", normalized)
    normalized = _MULTI_NEWLINE_RE.sub("\n\n", normalized)
    return normalized.strip()


def _detect_repeated_headers_footers(pages: list[ExtractedPage]) -> set[str]:
    """Detects identical running headers/footers repeated across >= 60% of pages (min 3 pages)."""
    readable_pages = [p for p in pages if p.readable and p.blocks]
    if len(readable_pages) < 3:
        return set()

    edge_counter: Counter[str] = Counter()
    for p in readable_pages:
        first_txt = p.blocks[0].text.strip()
        last_txt = p.blocks[-1].text.strip()
        if 0 < len(first_txt) <= 100:
            edge_counter[first_txt] += 1
        if 0 < len(last_txt) <= 100 and last_txt != first_txt:
            edge_counter[last_txt] += 1

    threshold = max(3, int(len(readable_pages) * 0.6))
    return {txt for txt, count in edge_counter.items() if count >= threshold}


def clean_extracted_document(doc: ExtractedDocument) -> ExtractedDocument:
    repeated = _detect_repeated_headers_footers(doc.pages)
    cleaned_pages: list[ExtractedPage] = []

    for page in doc.pages:
        new_blocks: list[ExtractedBlock] = []
        cursor = 0
        raw_parts: list[str] = []

        for blk in page.blocks:
            cleaned_txt = clean_text_preserve_meaning(blk.text)
            if not cleaned_txt:
                continue
            if cleaned_txt in repeated and blk.block_type not in ("clause", "table"):
                continue

            start = cursor
            end = start + len(cleaned_txt)
            cursor = end + 2
            raw_parts.append(cleaned_txt)
            new_blocks.append(
                ExtractedBlock(
                    block_type=blk.block_type,
                    text=cleaned_txt,
                    page_number=page.page_number,
                    char_start=start,
                    char_end=end,
                    section_title=(
                        clean_text_preserve_meaning(blk.section_title)
                        if blk.section_title
                        else None
                    ),
                )
            )

        cleaned_pages.append(
            ExtractedPage(
                page_number=page.page_number,
                raw_text="\n\n".join(raw_parts),
                blocks=new_blocks,
                readable=page.readable,
                ocr_used=page.ocr_used,
                unreadable_reason=page.unreadable_reason,
            )
        )

    return ExtractedDocument(
        extension=doc.extension,
        page_count=doc.page_count,
        unreadable_pages_count=doc.unreadable_pages_count,
        ocr_applied=doc.ocr_applied,
        pages=cleaned_pages,
        metadata={**doc.metadata, "stripped_repeated_headers": len(repeated)},
    )
