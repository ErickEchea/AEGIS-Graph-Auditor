"""Live E2E tests for Phase 7 Smart Auditing (Clauses, Inconsistencies, Hidden Relations, Timeline) & Celery PDF Reports."""

from __future__ import annotations

import asyncio
import hashlib
import uuid

import fitz
import pytest
from httpx import AsyncClient

from tests.conftest import make_sample_docx, make_sample_pdf


async def _wait_ingestion(client: AsyncClient, headers: dict[str, str], job_id: str) -> dict:
    deadline = asyncio.get_event_loop().time() + 180.0
    while asyncio.get_event_loop().time() < deadline:
        resp = await client.get(f"/api/v1/ingestion/{job_id}", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        if body["status"] in ("COMPLETED", "PARTIAL", "FAILED", "CANCELLED"):
            return body
        await asyncio.sleep(1.5)
    raise TimeoutError(f"Ingestion job {job_id} timed out")


async def _wait_report(client: AsyncClient, headers: dict[str, str], report_id: str) -> dict:
    deadline = asyncio.get_event_loop().time() + 60.0
    while asyncio.get_event_loop().time() < deadline:
        resp = await client.get(f"/api/v1/reports/{report_id}", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        if body["status"] in ("completed", "failed"):
            return body
        await asyncio.sleep(1.0)
    raise TimeoutError(f"Report {report_id} timed out")


@pytest.mark.asyncio
async def test_phase7_smart_auditing_timeline_and_async_pdf_report_e2e(
    api_client: AsyncClient,
) -> None:
    # 1. Register Org A (auditor) and Org B (outsider isolation verification)
    reg_a = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase7_a_{uuid.uuid4().hex[:8]}@aegis-auditor.com",
            "full_name": "Elena Auditora P7",
            "password": "AegisStrong#2026",
            "organization_name": f"Phase7 Org A {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg_a.status_code == 201
    ws_a = reg_a.json()["default_workspace_id"]
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

    reg_b = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase7_b_{uuid.uuid4().hex[:8]}@aegis-auditor.com",
            "full_name": "Externo P7",
            "password": "AegisStrong#2026",
            "organization_name": f"Phase7 Org B {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg_b.status_code == 201
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # 2. Create project and upload TWO contracts with intentional divergences + shared project bridge
    proj = await api_client.post(
        f"/api/v1/workspaces/{ws_a}/projects",
        headers=headers_a,
        json={"name": "Proyecto Orion", "code": "PRJ-OR7", "description": "Auditoría Fase 7"},
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    pdf_main = make_sample_pdf(
        [
            (
                "CONTRATO MARCO PROYECTO ORION\n\n"
                "CLÁUSULA 1. VIGENCIA Y MONTO\n"
                "Proveedor Delta S.A. presta servicios críticos al Proyecto Orion por un valor total "
                "de USD 120,000 con vigencia desde el 2026-01-15 hasta el 2027-01-15."
            ),
            (
                "CLÁUSULA 9. PENALIZACIONES\n"
                "Proveedor Delta S.A. acepta una cláusula de penalización del 5% mensual "
                "por retrasos mayores a 5 días hábiles en entregables del Proyecto Orion, salvo fuerza mayor."
            ),
        ]
    )
    docx_addendum = make_sample_docx(
        [
            "ANEXO MODIFICATORIO 02 - PROYECTO ORION",
            (
                "CLÁUSULA 9. MODIFICACIÓN DE PENALIZACIONES Y MONTO. "
                "Proveedor Delta S.A. y Proveedor Gamma S.L. suministran módulos al Proyecto Orion por un "
                "valor actualizado de USD 185,000 con vigencia hasta el 2026-09-30. "
                "La penalización aplicable será del 12% mensual por retrasos mayores a 15 días hábiles, salvo fuerza mayor."
            ),
        ]
    )

    up = await api_client.post(
        f"/api/v1/projects/{project_id}/documents/upload",
        headers=headers_a,
        data={"classification": "contract"},
        files=[
            ("files", ("Contrato_Principal_P7.pdf", pdf_main, "application/pdf")),
            (
                "files",
                (
                    "Anexo_Modificatorio_P7.docx",
                    docx_addendum,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
    )
    assert up.status_code == 202
    uploaded = up.json()["uploaded"]
    doc_a_id = uploaded[0]["document_id"]
    doc_b_id = uploaded[1]["document_id"]

    j1 = await _wait_ingestion(api_client, headers_a, uploaded[0]["job_id"])
    j2 = await _wait_ingestion(api_client, headers_a, uploaded[1]["job_id"])
    assert j1["status"] == "COMPLETED", j1
    assert j2["status"] == "COMPLETED", j2

    # 3. CLAUSE COMPARATOR
    cmp_resp = await api_client.post(
        "/api/v1/findings/compare-clauses",
        headers=headers_a,
        json={
            "workspace_id": ws_a,
            "document_a_id": doc_a_id,
            "document_b_id": doc_b_id,
            "min_similarity": 0.45,
            "persist_findings": True,
        },
    )
    assert cmp_resp.status_code == 200, cmp_resp.text
    cmp_data = cmp_resp.json()
    assert len(cmp_data["matches"]) >= 1
    assert "equivalencia jurídica" in cmp_data["disclaimer"].lower()
    diffs_text = " ".join(
        d for m in cmp_data["matches"] for d in m["textual_differences"]
    )
    assert ("5%" in diffs_text and "12%" in diffs_text) or ("120,000" in diffs_text)

    # 4. INCONSISTENCY DETECTOR
    inc_resp = await api_client.post(
        "/api/v1/findings/detect-inconsistencies",
        headers=headers_a,
        json={"workspace_id": ws_a, "project_id": project_id, "persist_findings": True},
    )
    assert inc_resp.status_code == 200, inc_resp.text
    inc_data = inc_resp.json()
    assert inc_data["total_detected"] >= 1
    for finding in inc_data["findings"]:
        assert len(finding["evidences_json"]) >= 2

    # 5. HIDDEN RELATIONSHIP DETECTOR
    hid_resp = await api_client.post(
        "/api/v1/findings/detect-hidden-relationships",
        headers=headers_a,
        json={"workspace_id": ws_a, "project_id": project_id, "persist_findings": True},
    )
    assert hid_resp.status_code == 200, hid_resp.text
    assert "findings" in hid_resp.json()

    # 6. CHRONOLOGICAL TIMELINE
    tl_resp = await api_client.get(
        f"/api/v1/findings/timeline?workspace_id={ws_a}&project_id={project_id}",
        headers=headers_a,
    )
    assert tl_resp.status_code == 200, tl_resp.text
    tl_data = tl_resp.json()
    assert tl_data["total_events"] >= 2
    dates = [e["date_iso"] for e in tl_data["events"]]
    assert dates == sorted(dates)
    assert "2026-01-15" in dates

    # 7. LIST & TRIAGE FINDINGS + CROSS-WORKSPACE ISOLATION
    list_f = await api_client.get(
        f"/api/v1/findings?workspace_id={ws_a}", headers=headers_a
    )
    assert list_f.status_code == 200
    assert list_f.json()["total"] >= 1
    first_finding_id = list_f.json()["items"][0]["id"]

    patch_f = await api_client.patch(
        f"/api/v1/findings/{first_finding_id}",
        headers=headers_a,
        json={"status": "confirmed"},
    )
    assert patch_f.status_code == 200
    assert patch_f.json()["status"] == "confirmed"

    # Org B MUST NOT access Org A's findings
    assert (
        await api_client.get(f"/api/v1/findings?workspace_id={ws_a}", headers=headers_b)
    ).status_code == 404

    # 8. ASYNCHRONOUS REPORTLAB PDF REPORT VIA CELERY `reports` QUEUE
    req_rep = await api_client.post(
        "/api/v1/reports",
        headers=headers_a,
        json={
            "workspace_id": ws_a,
            "project_id": project_id,
            "title": "Informe Ejecutivo Proyecto Orion P7",
            "report_type": "executive_audit",
            "include_findings": True,
            "include_timeline": True,
        },
    )
    assert req_rep.status_code == 202, req_rep.text
    report_id = req_rep.json()["id"]

    rep_done = await _wait_report(api_client, headers_a, report_id)
    assert rep_done["status"] == "completed", rep_done
    assert rep_done["file_size_bytes"] > 2000
    assert len(rep_done["sha256_hash"]) == 64

    # Download PDF and inspect binary + extracted text via PyMuPDF
    dl = await api_client.get(f"/api/v1/reports/{report_id}/download", headers=headers_a)
    assert dl.status_code == 200
    assert "application/pdf" in dl.headers["content-type"]
    assert dl.content.startswith(b"%PDF-")
    assert hashlib.sha256(dl.content).hexdigest() == rep_done["sha256_hash"]

    pdf_doc = fitz.open(stream=dl.content, filetype="pdf")
    pdf_text = "\n".join(p.get_text() for p in pdf_doc)
    pdf_doc.close()
    assert "Informe Ejecutivo Proyecto Orion P7" in pdf_text
    assert "Contrato_Principal_P7.pdf" in pdf_text
    assert "no representan equivalencia jurídica" in pdf_text.lower()

    # Org B MUST NOT download Org A's PDF report
    assert (
        await api_client.get(f"/api/v1/reports/{report_id}/download", headers=headers_b)
    ).status_code == 404
