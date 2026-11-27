"""Live integration & security tests for Phase 3 Backend Core against PostgreSQL, Neo4j, Redis & Ollama."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from tests.conftest import make_sample_docx, make_sample_pdf


def _unique_email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@aegis-auditor.com"


@pytest.mark.asyncio
async def test_health_endpoints_live_infrastructure(api_client: AsyncClient) -> None:
    live = await api_client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"

    ready = await api_client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert body["checks"]["postgres"]["status"] == "up"
    assert body["checks"]["neo4j"]["status"] == "up"
    assert body["checks"]["redis"]["status"] == "up"


@pytest.mark.asyncio
async def test_auth_rotation_reuse_detection_and_password_reset(api_client: AsyncClient) -> None:
    email = _unique_email("admin_auth")
    password = "AegisStrong#2026"

    # 1. Register creates org, admin user, default workspace & session cookies
    reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Ana Auditor",
            "password": password,
            "organization_name": f"Org Auth {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    access_token = reg_data["access_token"]
    csrf_token = reg_data["csrf_token"]
    assert reg_data["default_workspace_id"] is not None
    old_refresh = reg.cookies.get("aegis_refresh_token")
    assert old_refresh is not None

    # 2. Refresh without CSRF header must fail with 403
    bad_csrf = await api_client.post("/api/v1/auth/refresh")
    assert bad_csrf.status_code == 403

    # 3. Valid Refresh rotates refresh token & CSRF token
    ref = await api_client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert ref.status_code == 200
    ref_data = ref.json()
    new_access = ref_data["access_token"]
    new_csrf = ref_data["csrf_token"]
    assert new_access != access_token
    assert new_csrf != csrf_token

    # 4. Replay of OLD refresh token triggers token-family revocation!
    api_client.cookies.set("aegis_refresh_token", old_refresh, path="/api/v1/auth")
    replay = await api_client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "REFRESH_REUSE_DETECTED"

    # 5. The rotated access token from the compromised family is now rejected too!
    me_after_reuse = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert me_after_reuse.status_code == 401

    # 6. Password reset flow (dev/test token)
    reset_req = await api_client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": email},
    )
    assert reset_req.status_code == 200
    dev_token = reset_req.json()["dev_reset_token"]
    assert dev_token is not None

    new_password = "AegisNewPass#2026"
    reset_confirm = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": dev_token, "new_password": new_password},
    )
    assert reset_confirm.status_code == 200

    # 7. Login succeeds with new password and fails with old password
    old_login = await api_client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert old_login.status_code == 401

    good_login = await api_client.post(
        "/api/v1/auth/login", json={"email": email, "password": new_password}
    )
    assert good_login.status_code == 200
    good_token = good_login.json()["access_token"]

    # 8. Brute-force account lockout after 5 failed attempts
    lock_email = _unique_email("lockout_user")
    reg_lock = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": lock_email,
            "full_name": "Lockout Test",
            "password": "LockStrong#2026",
            "organization_name": f"Org Lock {uuid.uuid4().hex[:6]}",
        },
    )
    assert reg_lock.status_code == 201
    for _ in range(5):
        bad = await api_client.post(
            "/api/v1/auth/login", json={"email": lock_email, "password": "WrongPassword#1"}
        )
        assert bad.status_code == 401
    locked = await api_client.post(
        "/api/v1/auth/login", json={"email": lock_email, "password": "LockStrong#2026"}
    )
    assert locked.status_code == 403
    assert locked.json()["error"]["code"] == "ACCOUNT_LOCKED"

    # 9. Logout revokes session
    out = await api_client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {good_token}"},
    )
    assert out.status_code == 200
    me_logged_out = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {good_token}"},
    )
    assert me_logged_out.status_code == 401


@pytest.mark.asyncio
async def test_multi_tenant_isolation_rbac_and_document_lifecycle(api_client: AsyncClient) -> None:
    # --- Register Org A Admin ---
    org_a_reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": _unique_email("org_a_admin"),
            "full_name": "Admin Org A",
            "password": "AegisStrong#2026",
            "organization_name": f"Org A {uuid.uuid4().hex[:6]}",
        },
    )
    assert org_a_reg.status_code == 201
    a_token = org_a_reg.json()["access_token"]
    a_ws_id = org_a_reg.json()["default_workspace_id"]
    a_headers = {"Authorization": f"Bearer {a_token}"}

    # --- Register Org B Admin (completely separate organization) ---
    org_b_reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "email": _unique_email("org_b_admin"),
            "full_name": "Admin Org B",
            "password": "AegisStrong#2026",
            "organization_name": f"Org B {uuid.uuid4().hex[:6]}",
        },
    )
    assert org_b_reg.status_code == 201
    b_headers = {"Authorization": f"Bearer {org_b_reg.json()['access_token']}"}

    # --- Org A Admin creates Viewer user and adds to Workspace A ---
    viewer_email = _unique_email("org_a_viewer")
    v_create = await api_client.post(
        "/api/v1/admin/users",
        headers=a_headers,
        json={
            "email": viewer_email,
            "full_name": "Viewer Org A",
            "password": "ViewerStrong#2026",
            "role": "viewer",
        },
    )
    assert v_create.status_code == 201
    add_member = await api_client.post(
        f"/api/v1/workspaces/{a_ws_id}/members",
        headers=a_headers,
        json={"email": viewer_email, "role": "viewer"},
    )
    assert add_member.status_code == 201

    v_login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": viewer_email, "password": "ViewerStrong#2026"},
    )
    assert v_login.status_code == 200
    v_headers = {"Authorization": f"Bearer {v_login.json()['access_token']}"}

    # --- RBAC: Viewer cannot create projects or access admin endpoints ---
    v_proj = await api_client.post(
        f"/api/v1/workspaces/{a_ws_id}/projects",
        headers=v_headers,
        json={"name": "Blocked Project", "code": "BLK-01"},
    )
    assert v_proj.status_code == 403
    v_admin = await api_client.get("/api/v1/admin/audit-logs", headers=v_headers)
    assert v_admin.status_code == 403

    # --- Admin Org A creates Project X ---
    proj_res = await api_client.post(
        f"/api/v1/workspaces/{a_ws_id}/projects",
        headers=a_headers,
        json={
            "name": "Proyecto X Auditoria",
            "code": "PRJ-X",
            "description": "Contratos y anexos del Proyecto X",
        },
    )
    assert proj_res.status_code == 201
    project_id = proj_res.json()["id"]

    # --- Multi-file upload (PDF + DOCX) returns HTTP 202 ---
    pdf_v1 = make_sample_pdf(
        [
            "Contrato Marco 001. Empresa Alfa actua como proveedor del Proyecto X.",
            "Pagina 2: Clausula de penalizacion del 5% mensual por retraso injustificado.",
        ]
    )
    docx_v1 = make_sample_docx(
        ["Informe tecnico: Proveedor Alfa reporta dependencia critica con Modulo Core."]
    )
    upload_res = await api_client.post(
        f"/api/v1/projects/{project_id}/documents/upload",
        headers=a_headers,
        data={"classification": "contract"},
        files=[
            ("files", ("Contrato_001.pdf", pdf_v1, "application/pdf")),
            (
                "files",
                (
                    "Informe_001.docx",
                    docx_v1,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
    )
    assert upload_res.status_code == 202
    uploaded = upload_res.json()["uploaded"]
    assert len(uploaded) == 2
    assert all(item["is_duplicate"] is False for item in uploaded)
    pdf_doc_id = uploaded[0]["document_id"]
    pdf_job_id = uploaded[0]["job_id"]

    # --- Duplicate upload is detected cleanly ---
    dup_res = await api_client.post(
        f"/api/v1/projects/{project_id}/documents/upload",
        headers=a_headers,
        files=[("files", ("Contrato_001_copia.pdf", pdf_v1, "application/pdf"))],
    )
    assert dup_res.status_code == 202
    assert dup_res.json()["uploaded"][0]["is_duplicate"] is True
    assert dup_res.json()["uploaded"][0]["duplicate_of_document_id"] == pdf_doc_id

    # --- Spoofed executable disguised as PDF is rejected ---
    spoof_res = await api_client.post(
        f"/api/v1/projects/{project_id}/documents/upload",
        headers=a_headers,
        files=[("files", ("evil.pdf", b"MZ\x90\x00not_a_pdf", "application/pdf"))],
    )
    assert spoof_res.status_code == 422

    # --- Viewer CAN preview & inspect job, CANNOT delete ---
    preview_v = await api_client.get(
        f"/api/v1/documents/{pdf_doc_id}/preview",
        headers=v_headers,
    )
    assert preview_v.status_code == 200
    assert preview_v.json()["page_count"] == 2
    assert "Empresa Alfa" in preview_v.json()["pages"][0]["text"]
    assert "penalizacion" in preview_v.json()["pages"][1]["text"]

    job_v = await api_client.get(f"/api/v1/ingestion/{pdf_job_id}", headers=v_headers)
    assert job_v.status_code == 200
    assert job_v.json()["status"] != "FAILED"

    del_v = await api_client.delete(f"/api/v1/documents/{pdf_doc_id}", headers=v_headers)
    assert del_v.status_code == 403

    # --- CROSS-ORG ISOLATION: Org B CANNOT access Org A workspace, project, doc, preview, or download ---
    assert (await api_client.get(f"/api/v1/workspaces/{a_ws_id}", headers=b_headers)).status_code == 404
    assert (await api_client.get(f"/api/v1/projects/{project_id}", headers=b_headers)).status_code == 404
    assert (await api_client.get(f"/api/v1/documents/{pdf_doc_id}", headers=b_headers)).status_code == 404
    assert (await api_client.get(f"/api/v1/documents/{pdf_doc_id}/preview", headers=b_headers)).status_code == 404
    assert (await api_client.get(f"/api/v1/documents/{pdf_doc_id}/download", headers=b_headers)).status_code == 404

    # --- Upload Version 2 + Download + Reprocess ---
    pdf_v2 = make_sample_pdf(["Contrato Marco 001 v2. Penalizacion actualizada al 8%."])
    v2_res = await api_client.post(
        f"/api/v1/documents/{pdf_doc_id}/versions",
        headers=a_headers,
        files={"file": ("Contrato_001_v2.pdf", pdf_v2, "application/pdf")},
    )
    assert v2_res.status_code == 202

    detail = await api_client.get(f"/api/v1/documents/{pdf_doc_id}", headers=a_headers)
    assert detail.status_code == 200
    assert detail.json()["version_number"] == 2
    assert len(detail.json()["versions"]) == 2

    dl = await api_client.get(f"/api/v1/documents/{pdf_doc_id}/download", headers=a_headers)
    assert dl.status_code == 200
    assert dl.content == pdf_v2

    reproc = await api_client.post(f"/api/v1/documents/{pdf_doc_id}/reprocess", headers=a_headers)
    assert reproc.status_code == 202

    # --- Dashboard real metrics & Audit logs ---
    dash = await api_client.get(
        f"/api/v1/analytics/workspaces/{a_ws_id}/dashboard", headers=a_headers
    )
    assert dash.status_code == 200
    assert dash.json()["documents_total"] >= 2
    assert dash.json()["active_projects"] >= 1

    logs = await api_client.get(
        f"/api/v1/admin/audit-logs?workspace_id={a_ws_id}", headers=a_headers
    )
    assert logs.status_code == 200
    assert logs.json()["total"] >= 3

    # --- Controlled Deletion hides document immediately ---
    del_a = await api_client.delete(f"/api/v1/documents/{pdf_doc_id}", headers=a_headers)
    assert del_a.status_code == 200
    after_del = await api_client.get(f"/api/v1/documents/{pdf_doc_id}", headers=a_headers)
    assert after_del.status_code == 404
