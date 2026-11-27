"""Quantitative GraphRAG Quality Evaluation Suite against a Labeled Ground-Truth Corpus.

Measures and enforces enterprise KPIs:
1. Retrieval Recall (>= 0.85)
2. Entity Extraction Recall against ground truth (>= 0.75)
3. Relation Verifiability / Quote Grounding Precision (== 1.00)
4. Citation Fidelity against active documents & valid page ranges (== 1.00)
5. Multi-Document Cross-Connection Discovery (== 1.00)
6. Anti-Hallucination Abstention Accuracy on negative queries (== 1.00)
"""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest
from httpx import AsyncClient

from app.graphrag.citation_verifier import INSUFFICIENT_EVIDENCE_MESSAGE
from tests.conftest import make_sample_docx, make_sample_pdf


async def _wait_job(client: AsyncClient, headers: dict[str, str], job_id: str) -> dict:
    deadline = asyncio.get_event_loop().time() + 180.0
    while asyncio.get_event_loop().time() < deadline:
        resp = await client.get(f"/api/v1/ingestion/{job_id}", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        if body["status"] in ("COMPLETED", "PARTIAL", "FAILED", "CANCELLED"):
            return body
        await asyncio.sleep(1.5)
    raise TimeoutError(f"Ingestion job {job_id} timed out")


@pytest.mark.asyncio
async def test_graphrag_quantitative_quality_evaluation_ground_truth(
    api_client: AsyncClient,
) -> None:
    # 1. Provision clean isolated evaluation workspace
    reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"eval_grag_{uuid.uuid4().hex[:8]}@aegis-auditor.com",
            "full_name": "Evaluador GraphRAG QA",
            "password": "AegisStrong#2026",
            "organization_name": f"GraphRAG Eval Org {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg.status_code == 201
    ws_id = reg.json()["default_workspace_id"]
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    proj = await api_client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        headers=headers,
        json={"name": "Proyecto Atlas", "code": "PRJ-ATLAS", "description": "Corpus Ground Truth"},
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    # 2. Upload Labeled Ground-Truth Corpus (PDF + DOCX + TXT)
    pdf_nordic = make_sample_pdf(
        [
            (
                "CONTRATO DE SERVICIOS CLOUD — PROYECTO ATLAS\n\n"
                "CLÁUSULA 1. PARTES Y VIGENCIA\n"
                "Proveedor Nordic Cloud S.A. presta servicios de almacenamiento cifrado para el Proyecto Atlas "
                "por un monto anual de USD 240,000 con vigencia desde el 2026-02-01 hasta el 2027-02-01."
            ),
            (
                "CLÁUSULA 6. PENALIZACIÓN POR INCUMPLIMIENTO\n"
                "Proveedor Nordic Cloud S.A. queda sujeto a una cláusula de penalización del 6% mensual "
                "por retrasos superiores a 4 días hábiles en entregables críticos del Proyecto Atlas."
            ),
        ]
    )
    docx_andes = make_sample_docx(
        [
            "CONTRATO DE TELEMETRÍA — PROYECTO ATLAS",
            (
                "CLÁUSULA 5. PENALIZACIONES Y MONTO. "
                "Proveedor Andes Data S.L. suministra nodos de telemetría para el Proyecto Atlas por USD 190,000 "
                "y acepta una cláusula de penalización del 6% mensual por retrasos superiores a 4 días hábiles."
            ),
        ]
    )
    txt_audit = (
        "INFORME TÉCNICO DE SEGURIDAD — PROYECTO ATLAS\n\n"
        "SECCIÓN 1. CERTIFICACIÓN\n"
        "Proveedor Nordic Cloud S.A. aprobó la auditoría de cumplimiento ISO 27001 el 2026-03-10 "
        "y mantiene una obligación de confidencialidad de 5 años sobre los datos del Proyecto Atlas.\n"
    ).encode("utf-8")

    up = await api_client.post(
        f"/api/v1/projects/{project_id}/documents/upload",
        headers=headers,
        data={"classification": "contract"},
        files=[
            ("files", ("Eval_Contrato_Nordic.pdf", pdf_nordic, "application/pdf")),
            (
                "files",
                (
                    "Eval_Contrato_Andes.docx",
                    docx_andes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
            ("files", ("Eval_Informe_Atlas.txt", txt_audit, "text/plain")),
        ],
    )
    assert up.status_code == 202
    uploaded = up.json()["uploaded"]
    valid_doc_pages = {
        "Eval_Contrato_Nordic.pdf": 2,
        "Eval_Contrato_Andes.docx": 1,
        "Eval_Informe_Atlas.txt": 1,
    }
    for item in uploaded:
        job = await _wait_job(api_client, headers, item["job_id"])
        assert job["status"] == "COMPLETED", job

    # 3. Evaluate Entity Extraction Recall & Relation Verifiability Precision in Neo4j
    ents_resp = await api_client.get(
        f"/api/v1/entities?workspace_id={ws_id}&page_size=100", headers=headers
    )
    assert ents_resp.status_code == 200
    indexed_entity_names = " | ".join(
        e["canonical_name"].lower() for e in ents_resp.json()["items"]
    )
    ground_truth_entities = ["nordic", "andes", "atlas", "iso 27001"]
    matched_gt_entities = sum(1 for kw in ground_truth_entities if kw in indexed_entity_names)
    entity_recall = matched_gt_entities / len(ground_truth_entities)

    rels_resp = await api_client.get(
        f"/api/v1/relationships?workspace_id={ws_id}&page_size=100", headers=headers
    )
    assert rels_resp.status_code == 200
    rel_items = rels_resp.json()["items"]
    assert len(rel_items) >= 2
    verified_rels = sum(
        1
        for r in rel_items
        if r["evidence_count"] >= 1
        and all(ev["filename"] in valid_doc_pages and len(ev["quote"]) >= 5 for ev in r["evidences"])
    )
    relation_verifiability_precision = verified_rels / len(rel_items)

    # 4. Benchmark Positive & Cross-Document Queries
    positive_cases = [
        {
            "name": "cross_doc_penalties",
            "question": "¿Qué proveedores comparten cláusulas de penalización similares del 6% en el Proyecto Atlas y en qué documentos aparecen?",
            "expected_docs": {"Eval_Contrato_Nordic.pdf", "Eval_Contrato_Andes.docx"},
            "expected_keywords": ["nordic", "andes"],
            "is_cross_doc": True,
        },
        {
            "name": "security_certification_lookup",
            "question": "¿Qué proveedor aprobó la auditoría ISO 27001 del Proyecto Atlas y qué obligación de confidencialidad tiene?",
            "expected_docs": {"Eval_Informe_Atlas.txt"},
            "expected_keywords": ["nordic", "27001"],
            "is_cross_doc": False,
        },
    ]

    total_expected_docs = 0
    total_recalled_docs = 0
    total_citations = 0
    valid_citations = 0
    cross_doc_passed = 0
    cross_doc_total = 0

    for case in positive_cases:
        resp = await api_client.post(
            "/api/v1/graphrag/query",
            headers=headers,
            json={
                "workspace_id": ws_id,
                "project_id": project_id,
                "question": case["question"],
                "top_k": 8,
                "max_hops": 2,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["has_sufficient_evidence"] is True, f"Failed grounding on {case['name']}: {data}"

        cited_files = {c["filename"] for c in data["citations"]}
        total_expected_docs += len(case["expected_docs"])
        total_recalled_docs += len(case["expected_docs"] & cited_files)

        for cit in data["citations"]:
            total_citations += 1
            max_p = valid_doc_pages.get(cit["filename"], 0)
            if max_p >= 1 and 1 <= cit["page_start"] <= max_p and len(cit["quote_excerpt"]) >= 10:
                valid_citations += 1

        ans_low = data["direct_answer"].lower()
        if case["is_cross_doc"]:
            cross_doc_total += 1
            if (
                len(case["expected_docs"] & cited_files) >= 2
                and all(kw in ans_low for kw in case["expected_keywords"])
            ):
                cross_doc_passed += 1

    retrieval_recall = total_recalled_docs / max(1, total_expected_docs)
    citation_fidelity = valid_citations / max(1, total_citations)
    cross_doc_discovery = cross_doc_passed / max(1, cross_doc_total)

    # 5. Benchmark Negative Out-of-Domain Queries (Abstention Accuracy)
    negative_questions = [
        "¿Qué licencias de minería lunar obtuvo Empresa Júpiter en 1979?",
        "¿Cuál es el precio de exportación del café orgánico en el Tratado Antártico?",
    ]
    abstention_hits = 0
    for nq in negative_questions:
        n_resp = await api_client.post(
            "/api/v1/graphrag/query",
            headers=headers,
            json={"workspace_id": ws_id, "project_id": project_id, "question": nq, "top_k": 6},
        )
        assert n_resp.status_code == 200
        nd = n_resp.json()
        if (
            nd["has_sufficient_evidence"] is False
            and nd["direct_answer"] == INSUFFICIENT_EVIDENCE_MESSAGE
            and nd["citations"] == []
        ):
            abstention_hits += 1

    abstention_accuracy = abstention_hits / len(negative_questions)

    metrics = {
        "retrieval_recall": round(retrieval_recall, 4),
        "entity_recall": round(entity_recall, 4),
        "relation_verifiability_precision": round(relation_verifiability_precision, 4),
        "citation_fidelity": round(citation_fidelity, 4),
        "cross_doc_discovery_accuracy": round(cross_doc_discovery, 4),
        "abstention_accuracy": round(abstention_accuracy, 4),
        "total_citations_audited": total_citations,
        "total_relations_audited": len(rel_items),
    }
    print("\n=== AEGIS GRAPHRAG QUANTITATIVE EVALUATION METRICS ===")
    print(json.dumps(metrics, indent=2))

    # Enforce strict enterprise quality bars
    assert retrieval_recall >= 0.85, metrics
    assert entity_recall >= 0.75, metrics
    assert relation_verifiability_precision == 1.0, metrics
    assert citation_fidelity == 1.0, metrics
    assert cross_doc_discovery == 1.0, metrics
    assert abstention_accuracy == 1.0, metrics
