"""TXT and Markdown structured extractor preserving headings, clauses, and logical pages."""

from __future__ import annotations

import re

from app.ingestion.schemas import ExtractedBlock, ExtractedDocument, ExtractedPage

_MD_HEADING_RE = re.compile(r"^#{1,6}\s+(.+)$")
_CLAUSE_RE = re.compile(
    r"^(?:CL[ÁA]USULA|ART[ÍI]CULO|SECCI[ÓO]N|ANEXO|CLAUSE|SECTION)\b", re.IGNORECASE
)


def extract_text(content: bytes, *, extension: str) -> ExtractedDocument:
    try:
        decoded = content.decode("utf-8")
    except UnicodeDecodeError:
        decoded = content.decode("latin-1", errors="replace")

    raw_paragraphs = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", decoded) if p.strip()]
    pages: list[ExtractedPage] = []
    cur_page = 1
    cur_blocks: list[ExtractedBlock] = []
    cur_texts: list[str] = []
    cur_chars = 0
    current_section = ""

    def flush() -> None:
        nonlocal cur_page, cur_blocks, cur_texts, cur_chars
        pages.append(
            ExtractedPage(
                page_number=cur_page,
                raw_text="\n\n".join(cur_texts),
                blocks=cur_blocks,
                readable=True,
                ocr_used=False,
            )
        )
        cur_page += 1
        cur_blocks = []
        cur_texts = []
        cur_chars = 0

    for para in raw_paragraphs:
        first_line = para.splitlines()[0].strip()
        md_match = _MD_HEADING_RE.match(first_line)
        if md_match:
            btype = "heading"
            current_section = md_match.group(1).strip()[:160]
        elif _CLAUSE_RE.match(first_line) and len(first_line) <= 200:
            btype = "clause"
            current_section = first_line[:160]
        elif "|" in first_line and para.count("|") >= 4:
            btype = "table"
        elif re.match(r"^[-*•]\s+", first_line):
            btype = "list"
        else:
            btype = "paragraph"

        if cur_chars > 3000 and cur_blocks:
            flush()

        start = cur_chars
        end = start + len(para)
        cur_chars = end + 2
        cur_texts.append(para)
        cur_blocks.append(
            ExtractedBlock(
                block_type=btype,
                text=para,
                page_number=cur_page,
                char_start=start,
                char_end=end,
                section_title=current_section or None,
            )
        )

    if cur_blocks or not pages:
        flush()

    return ExtractedDocument(
        extension=extension,
        page_count=len(pages),
        unreadable_pages_count=0,
        ocr_applied=False,
        pages=pages,
        metadata={"char_count": len(decoded)},
    )
