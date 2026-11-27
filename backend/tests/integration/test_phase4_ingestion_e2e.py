"""Live E2E integration test for Phase 4: Upload -> Celery Worker -> Ollama (bge-m3 + llama3.1) -> Neo4j Graph -> Merge Review."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.integrations.neo4j.client import get_neo4j_driver
from tests.conftest import make_sample_docx, make_sample_pdf


async def _wait_for_job_terminal(
    client: AsyncClient, headers: dict[str, str], job_id: str, timeout_s: float = 180.0
) -> dict:
    deadline = asyncio.get_event_loop().time() + timeout_s
    last_payload: dict = {}
    while asyncio.get_event_loop().time() < deadline:
        resp = await client.get(f"/api/v1/ingestion/{job_id}", headers=headers)
        assert resp.status_code == 200
        last_payload = resp.json()
        if last_payload["status"] in ("COMPLETED", "PARTIAL", "FAILED", "CANCELLED"):
            return last_payload
        await asyncio.sleep(1.5)
    raise TimeoutError(f"Ingestion job {job_id} did not finish within {timeout_s}s; last={last_payload}")


@pytest.mark.asyncio
async def test_phase4_real_celery_ollama_neo4j_ingestion_pipeline(api_client: AsyncClient) -> None:
    # 1. Register isolated org/workspace and create Proyecto X
    email = f"phase4_{uuid.uuid4().hex[:8]}@aegis-auditor.com"
    reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Carlos Knowledge Engineer",
            "password": "AegisStrong#2026",
            "organization_name": f"Phase4 Org {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    ws_id = reg.json()["default_workspace_id"]
    headers = {"Authorization": f"Bearer {token}"}

    proj = await api_client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        headers=headers,
        json={"name": "Proyecto X", "code": "PRJ-X4", "description": "Auditoria contractual"},
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    # 2. Upload real PDF contract + real DOCX technical addendum
    pdf_bytes = make_sample_pdf(
        [
            (
                "CONTRATO MARCO 001 - PROYECTO X\n\n"
                "CLÁUSULA 1. PARTES Y OBJETO\n"
                "Empresa Alfa S.A. actuará como proveedor tecnológico principal del Proyecto X "
                "para el cliente Corporación Horizonte, con inicio el 2026-01-15 y presupuesto de 450000 USD.\n\n"
                "CLÁUSULA 8. PENALIZACIONES\n"
                "Empresa Alfa S.A. estará sujeta a una penalización del 5% mensual por cada retraso "
                "mayor a 10 días en entregas del Proyecto X."
            )
        ]
    )
    docx_bytes = make_sample_docx(
        [
            (
                "ANEXO TÉCNICO 002 - PROYECTO X. "
                "Empresa Alfa Global S.A. suministrará el módulo de ciberseguridad del Proyecto X "
                "bajo la misma cláusula de penalización del 5% por incumplimiento de SLA antes del 2026-12-31."
            )
        ]
    )

    up = await api_client.post(
        f"/api/v1/projects/{project_id}/documents/upload",
        headers=headers,
        data={"classification": "contract"},
        files=[
            ("files", ("Contrato_001.pdf", pdf_bytes, "application/pdf")),
            (
                "files",
                (
                    "Anexo_002.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
    )
    assert up.status_code == 202
    items = up.json()["uploaded"]
    assert len(items) == 2

    # 3. Wait for real Celery worker to run all 10 stages (PyMuPDF/DOCX -> bge-m3 -> llama3.1 -> Neo4j)
    job1 = await _wait_for_job_terminal(api_client, headers, items[0]["job_id"])
    job2 = await _wait_for_job_terminal(api_client, headers, items[1]["job_id"])

    assert job1["status"] == "COMPLETED", f"Job 1 failed: {job1}"
    assert job2["status"] == "COMPLETED", f"Job 2 failed: {job2}"
    assert job1["progress_pct"] == 100
    assert job2["progress_pct"] == 100

    # Verify stage history recorded cleanly
    stages1 = [ev["stage"] for ev in job1["events"]]
    for expected_stage in ("VALIDATING", "EXTRACTING", "CHUNKING", "EMBEDDING", "ENTITY_EXTRACTION", "GRAPH_BUILDING", "INDEXING", "COMPLETED"):
        assert expected_stage in stages1

    # 4. Verify PostgreSQL version metrics & model provenance
    doc1_detail = await api_client.get(
        f"/api/v1/documents/{items[0]['document_id']}", headers=headers
    )
    assert doc1_detail.status_code == 200
    v1 = doc1_detail.json()["versions"][0]
    assert v1["embedding_model"] == "bge-m3"
    assert v1["embedding_dim"] == 1024
    assert v1["extraction_model"] is not None
    assert v1["chunk_count"] >= 1
    assert v1["entity_count"] >= 1
    assert v1["claim_count"] >= 1

    # 5. Verify Neo4j Knowledge Graph nodes, 1024d embeddings, Claims & SUPPORTED_BY provenance
    settings = get_settings()
    driver = get_neo4j_driver()
    async with driver.session(database=settings.neo4j_database) as session:
        rec = await (
            await session.run(
                """
                MATCH (dv:DocumentVersion {workspace_id: $ws_id, is_current: true})-[:HAS_CHUNK]->(c:Chunk)
                WITH count(DISTINCT c) AS chunks,
                     sum(CASE WHEN size(c.embedding) = 1024 THEN 1 ELSE 0 END) AS valid_vecs
                OPTIONAL MATCH (e:Entity {workspace_id: $ws_id, status: 'active'})
                WITH chunks, valid_vecs, count(DISTINCT e) AS entities
                OPTIONAL MATCH (cl:Claim {workspace_id: $ws_id, is_active: true})-[ev:SUPPORTED_BY]->(ch:Chunk)
                WHERE ev.quote IS NOT NULL AND ev.page_start >= 1
                RETURN chunks, valid_vecs, entities, count(DISTINCT cl) AS claims, count(ev) AS evidences
                """,
                ws_id=ws_id,
            )
        ).single()
        assert rec is not None
        assert rec["chunks"] >= 2
        assert rec["valid_vecs"] == rec["chunks"]
        assert rec["entities"] >= 2
        assert rec["claims"] >= 1
        assert rec["evidences"] >= 1

    # 6. Verify SSE endpoint emits valid event-stream payload for completed job
    sse = await api_client.get(
        f"/api/v1/ingestion/{items[0]['job_id']}/stream", headers=headers
    )
    assert sse.status_code == 200
    assert "text/event-stream" in sse.headers.get("content-type", "")
    assert "event: progress" in sse.text
    assert '"COMPLETED"' in sse.text

    # 7. Verify Dashboard real metrics now reflect Neo4j entities & claims (not fake zeros!)
    dash = await api_client.get(
        f"/api/v1/analytics/workspaces/{ws_id}/dashboard", headers=headers
    )
    assert dash.status_code == 200
    d_body = dash.json()
    assert d_body["documents_processed"] == 2
    assert d_body["entities_identified"] >= 2
    assert d_body["relationships_discovered"] >= 1
    assert d_body["chunks_indexed"] >= 2

    # 8. Verify Entity Merge Review API (list candidates; if any pending, test approve flow!)
    cands_resp = await api_client.get(
        f"/api/v1/workspaces/{ws_id}/entities/merge-candidates", headers=headers
    )
    assert cands_resp.status_code == 200
    cands = cands_resp.json()
    if cands:
        approve_resp = await api_client.post(
            f"/api/v1/workspaces/{ws_id}/entities/merge-candidates/{cands[0]['id']}/approve",
            headers=headers,
        )
        assert approve_resp.status_code == 200
        hist = await api_client.get(
            f"/api/v1/workspaces/{ws_id}/entities/merge-history", headers=headers
        )
        assert hist.status_code == 200
        assert len(hist.json()) >= 1
