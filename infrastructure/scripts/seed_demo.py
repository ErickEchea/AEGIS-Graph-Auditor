"""Idempotent Synthetic Demo Seeder for AEGIS GRAPH AUDITOR.

Creates a clearly labeled, isolated synthetic organization ("DEMO SINTÉTICA — Corporación Helios"),
uploads sample documents from `tests/fixtures/sample_docs/`, waits for real Celery + Ollama + Neo4j
ingestion, runs Smart Auditing detectors, and generates a sample ReportLab Executive PDF.

Usage:
    python infrastructure/scripts/seed_demo.py [--base-url http://127.0.0.1:8080/api/v1]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

DEMO_EMAIL = "demo.auditor@aegis-auditor.com"
DEMO_PASSWORD = "AegisDemo#2026"
DEMO_FULL_NAME = "Elena Auditora (Demo)"
DEMO_ORG_NAME = "DEMO SINTÉTICA — Corporación Helios"
DEMO_PROJECT_NAME = "Proyecto X (Demo Sintética)"
DEMO_PROJECT_CODE = "PRJ-DEMO-X"


def _api_json(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    payload: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = raw
        return exc.code, parsed


def _upload_multipart(
    base_url: str,
    path: str,
    token: str,
    classification: str,
    file_paths: list[Path],
) -> tuple[int, Any]:
    boundary = f"----AegisSeedBoundary{uuid.uuid4().hex}"
    body = bytearray()

    # classification form field
    body.extend(f"--{boundary}\r\n".encode())
    body.extend(b'Content-Disposition: form-data; name="classification"\r\n\r\n')
    body.extend(f"{classification}\r\n".encode())

    for fp in file_paths:
        content_type = "text/markdown" if fp.suffix.lower() == ".md" else "text/plain"
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="files"; filename="{fp.name}"\r\n'.encode("utf-8")
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode())
        body.extend(fp.read_bytes())
        body.extend(b"\r\n")

    body.extend(f"--{boundary}--\r\n".encode())

    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
    req = urllib.request.Request(
        url,
        data=bytes(body),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed isolated synthetic demo data into AEGIS.")
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8080/api/v1",
        help="AEGIS API v1 base URL (default: http://127.0.0.1:8080/api/v1)",
    )
    args = parser.parse_args()
    base_url: str = args.base_url

    repo_root = Path(__file__).resolve().parents[2]
    sample_dir = repo_root / "tests" / "fixtures" / "sample_docs"
    sample_files = sorted(
        p for p in sample_dir.iterdir() if p.is_file() and p.suffix.lower() in {".txt", ".md", ".pdf", ".docx"}
    )
    if not sample_files:
        print(f"[ERROR] No sample documents found in {sample_dir}", file=sys.stderr)
        return 1

    print(f"[1/6] Checking platform readiness at {base_url}/health/ready ...")
    status_code, health = _api_json(base_url, "GET", "/health/ready")
    if status_code != 200:
        print(f"[ERROR] Platform not ready (HTTP {status_code}): {health}", file=sys.stderr)
        return 1
    print(f"      Status: {health.get('status')} (Ollama: {health.get('checks', {}).get('ollama', {}).get('status')})")

    print("[2/6] Authenticating or creating isolated synthetic demo organization ...")
    code, auth = _api_json(
        base_url,
        "POST",
        "/auth/login",
        payload={"email": DEMO_EMAIL, "password": DEMO_PASSWORD},
    )
    if code != 200:
        code, auth = _api_json(
            base_url,
            "POST",
            "/auth/register",
            payload={
                "email": DEMO_EMAIL,
                "full_name": DEMO_FULL_NAME,
                "password": DEMO_PASSWORD,
                "organization_name": DEMO_ORG_NAME,
            },
        )
        if code != 201:
            print(f"[ERROR] Failed to register demo account (HTTP {code}): {auth}", file=sys.stderr)
            return 1
        print(f"      Created isolated organization: {DEMO_ORG_NAME}")
    else:
        print(f"      Reusing existing demo account: {DEMO_EMAIL}")

    token: str = auth["access_token"]
    ws_id: str = auth["default_workspace_id"]

    print("[3/6] Ensuring synthetic project exists ...")
    code, proj_list = _api_json(base_url, "GET", f"/workspaces/{ws_id}/projects?page_size=50", token=token)
    assert code == 200, proj_list
    existing = next((p for p in proj_list["items"] if p["code"] == DEMO_PROJECT_CODE), None)
    if existing:
        project_id = existing["id"]
        print(f"      Reusing project {DEMO_PROJECT_CODE} ({project_id})")
    else:
        code, created = _api_json(
            base_url,
            "POST",
            f"/workspaces/{ws_id}/projects",
            token=token,
            payload={
                "name": DEMO_PROJECT_NAME,
                "code": DEMO_PROJECT_CODE,
                "description": "Expediente sintético de demostración con contratos, adenda e informe técnico.",
            },
        )
        if code != 201:
            print(f"[ERROR] Failed to create project: {created}", file=sys.stderr)
            return 1
        project_id = created["id"]
        print(f"      Created project {DEMO_PROJECT_CODE} ({project_id})")

    print(f"[4/6] Uploading {len(sample_files)} synthetic sample documents & awaiting Celery ingestion ...")
    code, up = _upload_multipart(
        base_url,
        f"/projects/{project_id}/documents/upload",
        token,
        "contract",
        sample_files,
    )
    if code != 202:
        print(f"[ERROR] Upload failed (HTTP {code}): {up}", file=sys.stderr)
        return 1

    doc_ids: dict[str, str] = {}
    for item in up["uploaded"]:
        doc_ids[item["original_filename"]] = item["document_id"]
        if item.get("is_duplicate"):
            print(f"      [SKIP] {item['original_filename']} already indexed (SHA-256 deduplicated)")
            continue
        job_id = item["job_id"]
        deadline = time.time() + 180.0
        while time.time() < deadline:
            jc, job = _api_json(base_url, "GET", f"/ingestion/{job_id}", token=token)
            if jc == 200 and job["status"] in ("COMPLETED", "PARTIAL", "FAILED", "CANCELLED"):
                print(f"      [{job['status']}] {item['original_filename']} ({job['progress_pct']}%)")
                break
            time.sleep(2.0)

    print("[5/6] Running Smart Auditing detectors (Clauses, Inconsistencies, Hidden Relations) ...")
    doc_a = doc_ids.get("01_Contrato_Proveedor_Alfa_Proyecto_X.txt")
    doc_b = doc_ids.get("03_Adenda_Modificatoria_Alfa_Proyecto_X.txt")
    if doc_a and doc_b and doc_a != doc_b:
        c_code, cmp_res = _api_json(
            base_url,
            "POST",
            "/findings/compare-clauses",
            token=token,
            payload={
                "workspace_id": ws_id,
                "document_a_id": doc_a,
                "document_b_id": doc_b,
                "min_similarity": 0.45,
                "persist_findings": True,
            },
        )
        print(f"      Clause comparison: HTTP {c_code}, matches={len(cmp_res.get('matches', [])) if isinstance(cmp_res, dict) else 0}")

    i_code, inc_res = _api_json(
        base_url,
        "POST",
        "/findings/detect-inconsistencies",
        token=token,
        payload={"workspace_id": ws_id, "project_id": project_id, "persist_findings": True},
    )
    print(f"      Inconsistency scan: HTTP {i_code}, detected={inc_res.get('total_detected', 0) if isinstance(inc_res, dict) else 0}")

    h_code, hid_res = _api_json(
        base_url,
        "POST",
        "/findings/detect-hidden-relationships",
        token=token,
        payload={"workspace_id": ws_id, "project_id": project_id, "persist_findings": True},
    )
    print(f"      Hidden relations scan: HTTP {h_code}, detected={hid_res.get('total_detected', 0) if isinstance(hid_res, dict) else 0}")

    print("[6/6] Requesting Executive PDF Audit Report via Celery `reports` worker ...")
    r_code, rep = _api_json(
        base_url,
        "POST",
        "/reports",
        token=token,
        payload={
            "workspace_id": ws_id,
            "project_id": project_id,
            "title": "Informe Ejecutivo Demo — Proyecto X",
            "report_type": "executive_audit",
            "include_findings": True,
            "include_timeline": True,
        },
    )
    if r_code == 202:
        rep_id = rep["id"]
        deadline = time.time() + 45.0
        while time.time() < deadline:
            rc, r_state = _api_json(base_url, "GET", f"/reports/{rep_id}", token=token)
            if rc == 200 and r_state["status"] in ("completed", "failed"):
                print(
                    f"      Report status: {r_state['status']} ({r_state.get('file_size_bytes')} bytes)"
                )
                break
            time.sleep(1.5)

    print("\n=== DEMO SINTÉTICA LISTA ===")
    print("URL Frontend : http://127.0.0.1:8080")
    print(f"Usuario Demo : {DEMO_EMAIL}")
    print(f"Contraseña   : {DEMO_PASSWORD}")
    print(f"Organización : {DEMO_ORG_NAME}")
    print(f"Proyecto     : {DEMO_PROJECT_NAME} ({DEMO_PROJECT_CODE})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
