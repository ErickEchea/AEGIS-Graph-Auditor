"""DOCX extractor using python-docx preserving headings, clause hierarchy, tables, and page breaks."""

from __future__ import annotations

import io
import re
from collections.abc import Iterator

import docx as python_docx
from docx.document import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.ingestion.schemas import ExtractedBlock, ExtractedDocument, ExtractedPage

_CLAUSE_RE = re.compile(
    r"^(?:CL[ÁA]USULA|ART[ÍI]CULO|SECCI[ÓO]N|ANEXO|SECTION|ARTICLE|CLAUSE|\d+(?:\.\d+)*\.)\b",
    re.IGNORECASE,
)


def _iter_block_items(parent: DocxDocument) -> Iterator[Paragraph | Table]:
    body = parent.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, parent)
        elif isinstance(child, CT_Tbl):
            yield Table(child, parent)


def _has_explicit_page_break(paragraph: Paragraph) -> bool:
    xml = paragraph._p.xml
    return 'w:type="page"' in xml or "<w:lastRenderedPageBreak" in xml


def extract_docx(content: bytes) -> ExtractedDocument:
    doc = python_docx.Document(io.BytesIO(content))
    core = doc.core_properties
    meta = {
        "title": core.title or "",
        "author": core.author or "",
        "subject": core.subject or "",
    }

    pages: list[ExtractedPage] = []
    cur_page_num = 1
    cur_blocks: list[ExtractedBlock] = []
    cur_texts: list[str] = []
    cur_chars = 0
    current_section = ""

    def flush_page() -> None:
        nonlocal cur_page_num, cur_blocks, cur_texts, cur_chars
        if cur_blocks or cur_page_num == 1:
            pages.append(
                ExtractedPage(
                    page_number=cur_page_num,
                    raw_text="\n\n".join(cur_texts),
                    blocks=cur_blocks,
                    readable=True,
                    ocr_used=False,
                )
            )
            cur_page_num += 1
            cur_blocks = []
            cur_texts = []
            cur_chars = 0

    for item in _iter_block_items(doc):
        if isinstance(item, Paragraph):
            if _has_explicit_page_break(item) and cur_blocks:
                flush_page()
            text = item.text.strip()
            if not text:
                continue

            style_name = (item.style.name or "").lower() if item.style else ""
            if "heading" in style_name or "title" in style_name:
                btype = "heading"
                current_section = text[:160]
            elif _CLAUSE_RE.match(text) and len(text) <= 200:
                btype = "clause"
                current_section = text.splitlines()[0][:160]
            elif "list" in style_name:
                btype = "list"
            else:
                btype = "paragraph"

            if cur_chars > 2800 and cur_blocks:
                flush_page()

            start = cur_chars
            end = start + len(text)
            cur_chars = end + 2
            cur_texts.append(text)
            cur_blocks.append(
                ExtractedBlock(
                    block_type=btype,
                    text=text,
                    page_number=cur_page_num,
                    char_start=start,
                    char_end=end,
                    section_title=current_section or None,
                )
            )
        else:
            rows_out: list[str] = []
            for row in item.rows:
                cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
                if any(cells):
                    rows_out.append(" | ".join(cells))
            if not rows_out:
                continue
            table_txt = "\n".join(rows_out)
            if cur_chars > 2800 and cur_blocks:
                flush_page()
            start = cur_chars
            end = start + len(table_txt)
            cur_chars = end + 2
            cur_texts.append(table_txt)
            cur_blocks.append(
                ExtractedBlock(
                    block_type="table",
                    text=table_txt,
                    page_number=cur_page_num,
                    char_start=start,
                    char_end=end,
                    section_title=current_section or None,
                )
            )

    if cur_blocks or not pages:
        flush_page()

    return ExtractedDocument(
        extension="docx",
        page_count=len(pages),
        unreadable_pages_count=0,
        ocr_applied=False,
        pages=pages,
        metadata=meta,
    )
