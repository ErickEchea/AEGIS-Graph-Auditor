"""Unit tests for Phase 4 extractors, cleaner, chunker, quote verification, and Entity Resolution."""

from __future__ import annotations

import io

import docx as python_docx
import fitz
from PIL import Image

from app.ingestion.chunker import build_structural_chunks
from app.ingestion.cleaner import clean_extracted_document, clean_text_preserve_meaning
from app.ingestion.entity_resolution import (
    ExistingGraphEntity,
    normalize_entity_name,
    resolve_entities,
)
from app.ingestion.extractor_ner import (
    align_quote_in_chunk,
    extract_entities_and_claims_for_chunk,
)
from app.ingestion.extractors.base import extract_document_content
from app.ingestion.schemas import (
    ChunkExtractionSchema,
    DocumentChunk,
    EntityType,
    LLMExtractedClaim,
    LLMExtractedEntity,
    VerifiedMention,
)
from app.integrations.llm.base import ModelIdentity
from tests.conftest import make_sample_pdf


class _FakeLLM:
    def __init__(self, output: ChunkExtractionSchema) -> None:
        self._output = output

    @property
    def identity(self) -> ModelIdentity:
        return ModelIdentity(provider="fake", model_name="fake-llm", model_version="fake@1")

    def generate_structured(self, **kwargs):  # noqa: ARG002
        return self._output

    def generate_text(self, **kwargs) -> str:  # noqa: ARG002
        return ""


def test_pdf_extraction_cleaning_and_structural_chunking() -> None:
    pdf_bytes = make_sample_pdf(
        [
            "CONFIDENCIAL - EMPRESA ALFA\n\nCLÁUSULA 1. OBJETO\nLa Empresa Alfa S.A. actuará como proveedor del Proyecto X desde el 2026-01-15 por un monto de $250,000 USD.",
            "CONFIDENCIAL - EMPRESA ALFA\n\nCLÁUSULA 8. PENALIZACIONES\nEn caso de retraso superior a 10 días hábiles se aplicará una penalización del 5% mensual sobre el monto facturado.",
            "CONFIDENCIAL - EMPRESA ALFA\n\nCLÁUSULA 9. VIGENCIA\nEl contrato vence el 2027-12-31 y está sujeto a auditoría semestral.",
        ]
    )
    extracted = extract_document_content(extension="pdf", content=pdf_bytes, enable_ocr=False)
    assert extracted.page_count == 3
    assert extracted.unreadable_pages_count == 0

    cleaned = clean_extracted_document(extracted)
    chunks = build_structural_chunks(
        extracted=cleaned,
        workspace_id="ws-1",
        project_id="proj-1",
        document_id="doc-1",
        document_version_id="ver-1",
        document_filename="Contrato_001.pdf",
        chunk_size=500,
        chunk_overlap=80,
    )
    assert len(chunks) >= 2
    assert chunks[0].page_start == 1
    assert any("2026-01-15" in c.text and "$250,000 USD" in c.text for c in chunks)
    assert any(c.page_start == 2 and "5%" in c.text for c in chunks)
    # Deterministic IDs across repeated calls
    chunks_again = build_structural_chunks(
        extracted=cleaned,
        workspace_id="ws-1",
        project_id="proj-1",
        document_id="doc-1",
        document_version_id="ver-1",
        document_filename="Contrato_001.pdf",
        chunk_size=500,
        chunk_overlap=80,
    )
    assert [c.chunk_id for c in chunks] == [c.chunk_id for c in chunks_again]


def test_pdf_scanned_unreadable_page_is_flagged_never_marked_readable() -> None:
    # Build a PDF containing ONLY a blank raster image (no selectable text)
    img_buf = io.BytesIO()
    Image.new("RGB", (200, 200), color="white").save(img_buf, format="PNG")
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Pagina 1 legible con texto contractual real.", fontsize=11)
    p2 = doc.new_page()
    p2.insert_image(fitz.Rect(20, 20, 180, 180), stream=img_buf.getvalue())
    pdf_bytes = doc.tobytes()
    doc.close()

    extracted = extract_document_content(extension="pdf", content=pdf_bytes, enable_ocr=False)
    assert extracted.page_count == 2
    assert extracted.unreadable_pages_count == 1
    assert extracted.pages[0].readable is True
    assert extracted.pages[1].readable is False


def test_docx_extraction_preserves_headings_and_tables() -> None:
    doc = python_docx.Document()
    doc.add_heading("CLÁUSULA 4. OBLIGACIONES DEL PROVEEDOR", level=1)
    doc.add_paragraph("Proveedor Beta S.L. entregará reportes mensuales al Proyecto X.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Entregable"
    table.cell(0, 1).text = "Penalización"
    table.cell(1, 0).text = "Hito 1"
    table.cell(1, 1).text = "5%"
    buf = io.BytesIO()
    doc.save(buf)

    extracted = extract_document_content(extension="docx", content=buf.getvalue())
    assert extracted.page_count >= 1
    all_blocks = [b for p in extracted.pages for b in p.blocks]
    assert any(b.block_type == "heading" for b in all_blocks)
    assert any(b.block_type == "table" and "Hito 1 | 5%" in b.text for b in all_blocks)


def test_cleaner_preserves_financial_and_date_tokens() -> None:
    raw = "Fecha:\t2026-05-31  —  Monto:  $1,450,000.50\x00 EUR  con  penali-\nzación del 7.5%."
    cleaned = clean_text_preserve_meaning(raw)
    assert "2026-05-31" in cleaned
    assert "$1,450,000.50 EUR" in cleaned
    assert "7.5%" in cleaned
    assert "penalización" in cleaned


def test_quote_verifier_keeps_grounded_claims_and_discards_hallucinations() -> None:
    chunk = DocumentChunk(
        chunk_id="chunk-1",
        document_id="doc-1",
        document_version_id="ver-1",
        workspace_id="ws-1",
        project_id="proj-1",
        document_filename="Contrato_001.pdf",
        chunk_index=0,
        page_start=12,
        page_end=12,
        char_start=100,
        char_end=260,
        section_title="CLÁUSULA 8",
        section_type="clause",
        text="La Empresa Alfa actuará como proveedor oficial del Proyecto X con penalización del 5%.",
        text_hash="abc",
    )
    assert align_quote_in_chunk("Empresa Alfa actuará como proveedor oficial del Proyecto X", chunk.text) is not None
    assert align_quote_in_chunk("Contrato firmado en Marte en 1999 por 999 millones", chunk.text) is None

    fake_llm = _FakeLLM(
        ChunkExtractionSchema(
            entities=[
                LLMExtractedEntity(name="Empresa Alfa", entity_type=EntityType.SUPPLIER),
                LLMExtractedEntity(name="Proyecto X", entity_type=EntityType.PROJECT),
                LLMExtractedEntity(name="Entidad Inventada XYZ", entity_type=EntityType.COMPANY),
            ],
            claims=[
                LLMExtractedClaim(
                    subject="Empresa Alfa",
                    subject_type=EntityType.SUPPLIER,
                    predicate="PROVEEDOR_DE",
                    object="Proyecto X",
                    object_type=EntityType.PROJECT,
                    confidence=0.95,
                    quote="La Empresa Alfa actuará como proveedor oficial del Proyecto X",
                    amount_value=5.0,
                    amount_currency="%",
                ),
                LLMExtractedClaim(
                    subject="Empresa Alfa",
                    subject_type=EntityType.SUPPLIER,
                    predicate="FABRICATED_REL",
                    object="Proyecto X",
                    object_type=EntityType.PROJECT,
                    confidence=0.99,
                    quote="Esta cita jamas existio en el contrato real ni en ninguna pagina.",
                ),
            ],
        )
    )
    mentions, claims, stats = extract_entities_and_claims_for_chunk(chunk=chunk, llm=fake_llm)
    assert len(claims) == 1
    assert claims[0].predicate == "PROVEEDOR_DE"
    assert stats["claims_discarded"] == 1
    assert stats["entities_discarded"] == 1
    assert all(m.surface_form != "Entidad Inventada XYZ" for m in mentions)


def test_entity_resolution_deterministic_merge_vs_ambiguous_proposal() -> None:
    assert normalize_entity_name("Microsoft Corporation") == "microsoft"
    assert normalize_entity_name("Microsoft Corp.") == "microsoft"
    assert normalize_entity_name("Microsoft") == "microsoft"
    assert normalize_entity_name("Empresa Alfa S.A. de C.V.") == "empresa alfa"

    existing = [
        ExistingGraphEntity(
            entity_id="ent-msft",
            canonical_name="Microsoft Corporation",
            normalized_name="microsoft",
            entity_type=EntityType.COMPANY.value,
            aliases=["Microsoft Corporation"],
        ),
        ExistingGraphEntity(
            entity_id="ent-alfa-global",
            canonical_name="Empresa Alfa Global",
            normalized_name="empresa alfa global",
            entity_type=EntityType.SUPPLIER.value,
            aliases=["Empresa Alfa Global"],
        ),
    ]
    mentions = [
        VerifiedMention(
            chunk_id="c1",
            surface_form="Microsoft Corp.",
            entity_type=EntityType.COMPANY,
            char_start=0,
            char_end=15,
        ),
        VerifiedMention(
            chunk_id="c2",
            surface_form="Empresa Alfa S.A.",
            entity_type=EntityType.SUPPLIER,
            char_start=0,
            char_end=17,
        ),
    ]
    resolved_map, proposals = resolve_entities(
        workspace_id="ws-1",
        mentions=mentions,
        existing_entities=existing,
        embedder=None,
    )
    # Deterministic equivalent maps to existing entity and adds alias
    msft = resolved_map[("microsoft corp.", EntityType.COMPANY.value)]
    assert msft.entity_id == "ent-msft"
    assert "Microsoft Corp." in msft.aliases

    # Ambiguous near-match MUST NOT auto-merge, and MUST emit a review proposal
    alfa = resolved_map[("empresa alfa s.a.", EntityType.SUPPLIER.value)]
    assert alfa.entity_id != "ent-alfa-global"
    assert len(proposals) >= 1
    assert any(
        {p.source_entity_id, p.target_entity_id} == {alfa.entity_id, "ent-alfa-global"}
        for p in proposals
    )
