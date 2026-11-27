"""Unit tests for Phase 7 Smart Auditing engines and ReportLab PDF generation."""

from __future__ import annotations

import fitz

from app.auditing.clause_comparator import compare_document_chunks
from app.auditing.inconsistency_detector import detect_inconsistencies_from_records
from app.auditing.timeline_analyzer import build_timeline_from_graph, parse_date_to_iso
from app.models.enums import FindingType
from app.reports.pdf_generator import build_audit_report_pdf


def test_clause_comparator_highlights_quantitative_diffs_and_analytical_disclaimer() -> None:
    chunks_a = [
        {
            "chunk_id": "ca1",
            "chunk_index": 0,
            "page_start": 2,
            "section_title": "CLÁUSULA 8. PENALIZACIONES",
            "text": (
                "Proveedor Alfa S.A. acepta una cláusula de penalización del 5% mensual "
                "por retrasos mayores a 5 días hábiles salvo fuerza mayor."
            ),
            "embedding": [1.0, 0.2, 0.1, 0.0],
        }
    ]
    chunks_b = [
        {
            "chunk_id": "cb1",
            "chunk_index": 0,
            "page_start": 1,
            "section_title": "CLÁUSULA 7. SANCIONES POR RETRASO",
            "text": (
                "Proveedor Beta S.L. acepta una cláusula de penalización del 12% mensual "
                "por retrasos mayores a 15 días hábiles salvo fuerza mayor."
            ),
            "embedding": [0.98, 0.22, 0.12, 0.0],
        }
    ]
    matches = compare_document_chunks(chunks_a=chunks_a, chunks_b=chunks_b, min_similarity=0.5)
    assert len(matches) == 1
    m = matches[0]
    assert m.semantic_similarity > 0.95
    assert "Penalización / multa" in m.shared_signals
    assert "Excepción / salvedad" in m.shared_signals
    diff_blob = " ".join(m.textual_differences)
    assert "5%" in diff_blob and "12%" in diff_blob
    assert "5 días" in diff_blob.lower() and "15 días" in diff_blob.lower()
    assert "equivalencia jurídica" in m.analytical_note.lower()


def test_inconsistency_detector_finds_cross_document_amount_penalty_and_date_conflicts() -> None:
    claims = [
        {
            "claim_id": "c1",
            "predicate": "MONTO_CONTRATO",
            "confidence": 0.92,
            "amount_value": 120000.0,
            "amount_currency": "USD",
            "effective_date": "2026-01-15",
            "expiry_date": "2027-01-15",
            "subject_id": "ent-delta",
            "subject_name": "Proveedor Delta S.A.",
            "object_id": "ent-orion",
            "object_name": "Proyecto Orion",
            "quote": "El monto acordado es de USD 120,000 con vencimiento el 2027-01-15.",
            "chunk_id": "ch1",
            "document_id": "doc-1",
            "document_version_id": "v1",
            "filename": "Contrato_Principal.pdf",
            "page_start": 1,
            "page_end": 1,
        },
        {
            "claim_id": "c2",
            "predicate": "MONTO_CONTRATO",
            "confidence": 0.9,
            "amount_value": 185000.0,
            "amount_currency": "USD",
            "effective_date": "2026-01-15",
            "expiry_date": "2026-09-30",
            "subject_id": "ent-delta",
            "subject_name": "Proveedor Delta S.A.",
            "object_id": "ent-orion",
            "object_name": "Proyecto Orion",
            "quote": "El monto modificado asciende a USD 185,000 con vencimiento el 2026-09-30.",
            "chunk_id": "ch2",
            "document_id": "doc-2",
            "document_version_id": "v2",
            "filename": "Anexo_Modificatorio.docx",
            "page_start": 1,
            "page_end": 1,
        },
    ]
    ent_chunks = [
        {
            "entity_id": "ent-delta",
            "entity_name": "Proveedor Delta S.A.",
            "entity_type": "SUPPLIER",
            "chunk_id": "ch1",
            "document_id": "doc-1",
            "document_version_id": "v1",
            "filename": "Contrato_Principal.pdf",
            "page_start": 2,
            "page_end": 2,
            "text": "Penalización del 5% mensual por retraso mayor a 5 días hábiles.",
        },
        {
            "entity_id": "ent-delta",
            "entity_name": "Proveedor Delta S.A.",
            "entity_type": "SUPPLIER",
            "chunk_id": "ch2",
            "document_id": "doc-2",
            "document_version_id": "v2",
            "filename": "Anexo_Modificatorio.docx",
            "page_start": 1,
            "page_end": 1,
            "text": "Penalización del 12% mensual por retraso mayor a 15 días hábiles.",
        },
    ]
    drafts = detect_inconsistencies_from_records(claims=claims, entity_chunks=ent_chunks)
    assert len(drafts) >= 3
    ftypes = {d.finding_type for d in drafts}
    assert FindingType.INCONSISTENCY in ftypes
    assert FindingType.TEMPORAL_CONFLICT in ftypes
    for d in drafts:
        assert len(d.evidences_json) >= 2
        doc_ids = {ev["document_id"] for ev in d.evidences_json}
        assert len(doc_ids) == 2


def test_timeline_analyzer_parses_multiformat_dates_and_detects_inverted_window() -> None:
    assert parse_date_to_iso("15 de marzo de 2026") == "2026-03-15"
    assert parse_date_to_iso("30/09/2026") == "2026-09-30"
    assert parse_date_to_iso("2027-01-10") == "2027-01-10"

    claims = [
        {
            "claim_id": "cl1",
            "predicate": "VIGENCIA_DE",
            "summary_text": "Contrato con fecha invertida",
            "effective_date": "2026-10-01",
            "expiry_date": "2026-05-01",
            "subject_name": "Contrato Anómalo",
            "object_name": "Proyecto Orion",
            "quote": "Vigencia del 2026-10-01 al 2026-05-01",
            "document_id": "d1",
            "document_version_id": "v1",
            "filename": "Anomalo.pdf",
            "page_start": 1,
        }
    ]
    chunks = [
        {
            "chunk_id": "ch1",
            "document_id": "d2",
            "document_version_id": "v2",
            "filename": "Hito.pdf",
            "page_start": 3,
            "section_title": "CLÁUSULA 2",
            "text": "La entrega inicial se pacta para el 10 de enero de 2026.",
            "mentioned_entities": ["Proyecto Orion"],
        }
    ]
    events, anomalies = build_timeline_from_graph(claims=claims, chunks=chunks)
    assert [e.date_iso for e in events] == ["2026-01-10", "2026-05-01", "2026-10-01"]
    assert len(anomalies) == 1
    assert anomalies[0]["type"] == "inverted_date_range"


def test_reportlab_pdf_generator_produces_readable_enterprise_audit_pdf() -> None:
    pdf_bytes = build_audit_report_pdf(
        {
            "title": "Informe de Auditoría Proyecto Orion",
            "report_type": "executive_audit",
            "workspace_name": "Workspace Auditoría",
            "project_name": "PRJ-ORION",
            "generated_by_name": "Elena Auditora",
            "llm_model": "llama3.1:8b",
            "embedding_model": "bge-m3",
            "documents": [
                {
                    "filename": "Contrato_Principal.pdf",
                    "classification": "contract",
                    "status": "COMPLETED",
                    "page_count": 4,
                    "sha256_hash": "abcdef0123456789abcdef",
                }
            ],
            "entities": [
                {
                    "canonical_name": "Proveedor Delta S.A.",
                    "entity_type": "SUPPLIER",
                    "document_count": 2,
                    "mention_count": 5,
                }
            ],
            "claims": [
                {
                    "subject_name": "Proveedor Delta S.A.",
                    "predicate": "PROVEEDOR_DE",
                    "object_name": "Proyecto Orion",
                    "confidence": 0.94,
                    "filename": "Contrato_Principal.pdf",
                    "page_start": 1,
                    "quote": "Proveedor Delta S.A. presta servicios para Proyecto Orion.",
                }
            ],
            "findings": [
                {
                    "title": "Porcentaje de penalización divergente",
                    "finding_type": "inconsistency",
                    "severity": "high",
                    "status": "open",
                    "summary": "5% en Contrato_Principal.pdf vs 12% en Anexo_Modificatorio.docx.",
                    "confidence_score": 0.88,
                    "evidences_json": [
                        {
                            "filename": "Contrato_Principal.pdf",
                            "page_start": 2,
                            "quote": "Penalización del 5% mensual.",
                        }
                    ],
                }
            ],
            "timeline": [
                {
                    "date_iso": "2026-01-15",
                    "title": "Inicio vigencia Contrato Principal",
                    "filename": "Contrato_Principal.pdf",
                    "page_start": 1,
                }
            ],
        }
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 2500

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    full_text = "\n".join(page.get_text() for page in doc)
    doc.close()

    assert "Informe de Auditoría Proyecto Orion" in full_text
    assert "Proveedor Delta S.A." in full_text
    assert "Contrato_Principal.pdf" in full_text
    assert "Porcentaje de penalización divergente" in full_text
    assert "no representan equivalencia jurídica" in full_text.lower()
