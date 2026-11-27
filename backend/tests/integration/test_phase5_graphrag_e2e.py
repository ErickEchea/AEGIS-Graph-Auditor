"""Live E2E tests for Phase 5 Hybrid GraphRAG, multi-document retrieval, anti-hallucination, isolation & Graph Explorer."""

from __future__ import annotations

import asyncio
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
    raise TimeoutError(f"Job {job_id} timed out")


@pytest.mark.asyncio
async def test_phase5_multidoc_graphrag_anti_hallucination_isolation_and_explorer(
    api_client: AsyncClient,
) -> None:
    # 1. Register Org A (source corpus) and Org B (isolated outsider)
    reg_a = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase5_a_{uuid.uuid4().hex[:8]}@aegis-auditor.com",
            "full_name": "Elena GraphRAG Lead",
            "password": "AegisStrong#2026",
            "organization_name": f"Phase5 Org A {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg_a.status_code == 201
    ws_a = reg_a.json()["default_workspace_id"]
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

    reg_b = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase5_b_{uuid.uuid4().hex[:8]}@aegis-auditor.com",
            "full_name": "Intruso Org B",
            "password": "AegisStrong#2026",
            "organization_name": f"Phase5 Org B {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg_b.status_code == 201
    ws_b = reg_b.json()["default_workspace_id"]
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # 2. Create Proyecto X in Workspace A
    proj = await api_client.post(
        f"/api/v1/workspaces/{ws_a}/projects",
        headers=headers_a,
        json={"name": "Proyecto X", "code": "PRJ-X5", "description": "Contratos de proveedores"},
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    # 3. Upload TWO separate contracts linking TWO different suppliers with penalty clauses to Proyecto X
    pdf_alfa = make_sample_pdf(
        [
            (
                "CONTRATO DE SUMINISTRO 001\n\n"
                "CLÁUSULA 1. OBJETO\n"
                "Proveedor Alfa S.A. presta servicios de infraestructura cloud para el Proyecto X "
                "con vigencia desde el 2026-01-10 hasta el 2027-01-10."
            ),
            (
                "CLÁUSULA 8. PENALIZACIONES\n"
                "Proveedor Alfa S.A. acepta una cláusula de penalización del 5% mensual sobre el valor "
                "facturado por retrasos mayores a 5 días hábiles en entregables del Proyecto X."
            ),
        ]
    )
    docx_beta = make_sample_docx(
        [
            "CONTRATO DE SERVICIOS 004 - PROYECTO X",
            (
                "CLÁUSULA 7. PENALIZACIÓN POR RETRASO. "
                "Proveedor Beta S.L. suministra sensores industriales al Proyecto X y queda sujeto "
                "a una cláusula de penalización del 5% mensual por demoras superiores a 5 días hábiles."
            ),
        ]
    )

    up = await api_client.post(
        f"/api/v1/projects/{project_id}/documents/upload",
        headers=headers_a,
        data={"classification": "contract"},
        files=[
            ("files", ("Contrato_Alfa_001.pdf", pdf_alfa, "application/pdf")),
            (
                "files",
                (
                    "Contrato_Beta_004.docx",
                    docx_beta,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
    )
    assert up.status_code == 202
    uploaded = up.json()["uploaded"]
    j1 = await _wait_job(api_client, headers_a, uploaded[0]["job_id"])
    j2 = await _wait_job(api_client, headers_a, uploaded[1]["job_id"])
    assert j1["status"] == "COMPLETED", j1
    assert j2["status"] == "COMPLETED", j2

    # 4. CORE PRODUCT QUERY: Multi-document Hybrid GraphRAG query
    core_question = (
        "¿Qué proveedores comparten cláusulas de penalización similares con el Proyecto X "
        "y en qué documentos aparecen?"
    )
    q_resp = await api_client.post(
        "/api/v1/graphrag/query",
        headers=headers_a,
        json={
            "workspace_id": ws_a,
            "project_id": project_id,
            "question": core_question,
            "top_k": 8,
            "max_hops": 2,
        },
    )
    assert q_resp.status_code == 200, q_resp.text
    q_data = q_resp.json()

    assert q_data["has_sufficient_evidence"] is True
    assert q_data["retrieval_metrics"]["vector_hits"] >= 1
    assert q_data["retrieval_metrics"]["fulltext_hits"] >= 1
    assert len(q_data["citations"]) >= 1

    # Verify verified citation metadata and cross-document presence
    cited_filenames = {c["filename"] for c in q_data["citations"]}
    assert cited_filenames.issubset({"Contrato_Alfa_001.pdf", "Contrato_Beta_004.docx"})
    assert len(cited_filenames) >= 2, f"Expected cross-doc citations from both files, got {cited_filenames}"
    for cit in q_data["citations"]:
        assert cit["page_start"] >= 1
        assert len(cit["quote_excerpt"]) >= 10

    answer_low = q_data["direct_answer"].lower()
    assert "alfa" in answer_low and "beta" in answer_low, f"Answer missed providers: {q_data['direct_answer']}"
    assert q_data["subgraph"]["total_nodes"] >= 2

    # Verify query history & citations persisted cleanly in PostgreSQL
    sess_list = await api_client.get(
        f"/api/v1/queries/sessions?workspace_id={ws_a}", headers=headers_a
    )
    assert sess_list.status_code == 200
    assert len(sess_list.json()) >= 1

    run_detail = await api_client.get(
        f"/api/v1/queries/{q_data['query_run_id']}", headers=headers_a
    )
    assert run_detail.status_code == 200
    assert len(run_detail.json()["citations"]) == len(q_data["citations"])

    # 5. ABSENCE OF EVIDENCE (Anti-Hallucination Test)
    no_ev_resp = await api_client.post(
        "/api/v1/graphrag/query",
        headers=headers_a,
        json={
            "workspace_id": ws_a,
            "question": "¿Qué vuelos espaciales realizó Corporación Neptuno hacia Saturno en 1985?",
            "top_k": 6,
        },
    )
    assert no_ev_resp.status_code == 200
    no_ev = no_ev_resp.json()
    assert no_ev["has_sufficient_evidence"] is False
    assert no_ev["direct_answer"] == INSUFFICIENT_EVIDENCE_MESSAGE
    assert no_ev["citations"] == []

    # 6. CROSS-WORKSPACE SECURITY ISOLATION IN GRAPHRAG & GRAPH EXPLORER
    # Org B querying its own empty workspace MUST NOT see any data from Org A's Neo4j graph
    iso_resp = await api_client.post(
        "/api/v1/graphrag/query",
        headers=headers_b,
        json={"workspace_id": ws_b, "question": core_question},
    )
    assert iso_resp.status_code == 200
    assert iso_resp.json()["has_sufficient_evidence"] is False
    assert iso_resp.json()["citations"] == []

    # Org B trying to pass Org A's workspace_id MUST be rejected with 404
    forbid_resp = await api_client.post(
        "/api/v1/graphrag/query",
        headers=headers_b,
        json={"workspace_id": ws_a, "question": core_question},
    )
    assert forbid_resp.status_code == 404
    assert (
        await api_client.get(f"/api/v1/graph/subgraph?workspace_id={ws_a}", headers=headers_b)
    ).status_code == 404

    # 7. KNOWLEDGE GRAPH EXPLORER, ENTITIES DIRECTORY, PROFILE & RELATIONSHIPS
    sg = await api_client.get(f"/api/v1/graph/subgraph?workspace_id={ws_a}", headers=headers_a)
    assert sg.status_code == 200
    assert sg.json()["total_nodes"] >= 2
    assert sg.json()["total_edges"] >= 1

    ents = await api_client.get(f"/api/v1/entities?workspace_id={ws_a}", headers=headers_a)
    assert ents.status_code == 200
    ent_items = ents.json()["items"]
    assert len(ent_items) >= 2

    first_eid = ent_items[0]["entity_id"]
    profile = await api_client.get(
        f"/api/v1/entities/{first_eid}?workspace_id={ws_a}", headers=headers_a
    )
    assert profile.status_code == 200
    assert len(profile.json()["documents"]) >= 1

    expanded = await api_client.get(
        f"/api/v1/graph/entities/{first_eid}/expand?workspace_id={ws_a}", headers=headers_a
    )
    assert expanded.status_code == 200
    assert expanded.json()["total_nodes"] >= 1

    rels = await api_client.get(f"/api/v1/relationships?workspace_id={ws_a}", headers=headers_a)
    assert rels.status_code == 200
    assert rels.json()["total"] >= 1

    sugg = await api_client.get(
        f"/api/v1/graphrag/suggestions?workspace_id={ws_a}", headers=headers_a
    )
    assert sugg.status_code == 200
    assert len(sugg.json()) >= 4
