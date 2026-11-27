"""Semantic-structural document chunker with deterministic IDs, offsets, and overlap."""

from __future__ import annotations

import hashlib
import re
import uuid

from app.ingestion.schemas import DocumentChunk, ExtractedBlock, ExtractedDocument

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ0-9\"(])")
_CHUNK_NAMESPACE = uuid.UUID("a3f5c8e0-7c4d-4d6f-9c31-91f44b8f10a2")


def _split_long_text(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    sentences = _SENTENCE_SPLIT_RE.split(text)
    if len(sentences) == 1:
        # Fallback to word-boundary splits (never slicing mid-word)
        words = text.split(" ")
        parts: list[str] = []
        current: list[str] = []
        cur_len = 0
        for w in words:
            if cur_len + len(w) + 1 > max_chars and current:
                parts.append(" ".join(current))
                overlap_words: list[str] = []
                ov_len = 0
                for prev in reversed(current):
                    if ov_len + len(prev) + 1 > overlap_chars:
                        break
                    overlap_words.insert(0, prev)
                    ov_len += len(prev) + 1
                current = overlap_words + [w]
                cur_len = sum(len(x) for x in current) + max(len(current) - 1, 0)
            else:
                current.append(w)
                cur_len += len(w) + 1
        if current:
            parts.append(" ".join(current))
        return parts

    parts = []
    buf: list[str] = []
    buf_len = 0
    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if buf_len + len(sent) + 1 > max_chars and buf:
            parts.append(" ".join(buf))
            ov: list[str] = []
            ov_len = 0
            for prev in reversed(buf):
                if ov_len + len(prev) + 1 > overlap_chars:
                    break
                ov.insert(0, prev)
                ov_len += len(prev) + 1
            buf = ov + [sent]
            buf_len = sum(len(x) for x in buf) + max(len(buf) - 1, 0)
        else:
            buf.append(sent)
            buf_len += len(sent) + 1
    if buf:
        parts.append(" ".join(buf))
    return parts


def build_structural_chunks(
    *,
    extracted: ExtractedDocument,
    workspace_id: str,
    project_id: str,
    document_id: str,
    document_version_id: str,
    document_filename: str,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
) -> list[DocumentChunk]:
    """Builds provenance-preserving chunks honoring heading, clause, and table boundaries."""
    all_blocks: list[ExtractedBlock] = []
    for page in extracted.pages:
        if page.readable:
            all_blocks.extend(page.blocks)

    if not all_blocks:
        return []

    chunks: list[DocumentChunk] = []
    buf_blocks: list[ExtractedBlock] = []
    buf_chars = 0
    active_section = ""

    def emit_buffer() -> None:
        nonlocal buf_blocks, buf_chars
        if not buf_blocks:
            return
        combined_text = "\n\n".join(b.text for b in buf_blocks).strip()
        if not combined_text:
            buf_blocks = []
            buf_chars = 0
            return

        page_start = buf_blocks[0].page_number
        page_end = buf_blocks[-1].page_number
        char_start = buf_blocks[0].char_start
        sec_title = buf_blocks[0].section_title or active_section
        types = {b.block_type for b in buf_blocks}
        if "table" in types:
            sec_type = "table"
        elif "clause" in types:
            sec_type = "clause"
        elif "heading" in types and len(buf_blocks) == 1:
            sec_type = "heading"
        else:
            sec_type = "paragraph"

        sub_texts = _split_long_text(combined_text, chunk_size, chunk_overlap)
        running_offset = char_start
        for sub in sub_texts:
            idx = len(chunks)
            det_id = str(uuid.uuid5(_CHUNK_NAMESPACE, f"{document_version_id}:{idx}"))
            text_hash = hashlib.sha256(sub.encode("utf-8")).hexdigest()
            chunks.append(
                DocumentChunk(
                    chunk_id=det_id,
                    document_id=document_id,
                    document_version_id=document_version_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    document_filename=document_filename,
                    chunk_index=idx,
                    page_start=page_start,
                    page_end=page_end,
                    char_start=running_offset,
                    char_end=running_offset + len(sub),
                    section_title=sec_title[:160],
                    section_type=sec_type,
                    text=sub,
                    text_hash=text_hash,
                )
            )
            running_offset += max(len(sub) - chunk_overlap, 1)

        # Retain trailing overlap block when appropriate
        if chunk_overlap > 0 and len(buf_blocks) > 1 and len(buf_blocks[-1].text) <= chunk_overlap:
            tail = buf_blocks[-1]
            buf_blocks = [tail]
            buf_chars = len(tail.text)
        else:
            buf_blocks = []
            buf_chars = 0

    for blk in all_blocks:
        if blk.section_title:
            active_section = blk.section_title

        page_changed = bool(buf_blocks) and blk.page_number != buf_blocks[-1].page_number
        is_structural_break = bool(buf_blocks) and (
            (blk.block_type == "clause" and (page_changed or buf_chars >= int(chunk_size * 0.2)))
            or (blk.block_type == "heading" and (page_changed or buf_chars >= int(chunk_size * 0.35)))
        )
        exceeds_limit = (buf_chars + len(blk.text) + 2) > chunk_size and bool(buf_blocks)

        if is_structural_break or exceeds_limit:
            emit_buffer()

        # Keep table isolated if adding it would bloat an existing prose buffer
        if blk.block_type == "table" and buf_blocks and buf_chars > int(chunk_size * 0.4):
            emit_buffer()

        buf_blocks.append(blk)
        buf_chars += len(blk.text) + 2

    if buf_blocks:
        emit_buffer()

    return chunks
