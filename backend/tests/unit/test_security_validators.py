"""Unit tests for password hashing, JWT tokens, triple file validation, and isolated storage."""

from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

import pytest

from app.core.exceptions import ForbiddenError, ValidationError
from app.security.file_validator import sanitize_filename, validate_document_upload
from app.security.passwords import hash_password, validate_password_strength, verify_password
from app.security.storage import IsolatedFileStorage
from app.security.tokens import create_access_token, decode_access_token
from tests.conftest import make_sample_docx, make_sample_pdf, make_zip_bomb_docx


def test_argon2_password_hash_and_strength() -> None:
    strong = "AegisAudit#2026!"
    validate_password_strength(strong)
    hashed = hash_password(strong)
    assert hashed.startswith("$argon2")
    assert verify_password(strong, hashed) is True
    assert verify_password("WrongPass#2026!", hashed) is False

    with pytest.raises(ValidationError):
        validate_password_strength("weakpass")


def test_jwt_access_token_roundtrip() -> None:
    uid, oid, sid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    token, expires_in = create_access_token(
        user_id=uid, organization_id=oid, role="admin", session_id=sid
    )
    assert expires_in > 0
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["org"] == str(oid)
    assert payload["sid"] == str(sid)
    assert payload["role"] == "admin"


def test_file_validator_accepts_valid_formats() -> None:
    pdf_bytes = make_sample_pdf(["Clausula 1: Penalizacion del 5% por retraso en Proyecto X."])
    v_pdf = validate_document_upload("Contrato_001.pdf", pdf_bytes)
    assert v_pdf.extension == "pdf"
    assert v_pdf.verified_mime_type == "application/pdf"
    assert len(v_pdf.sha256_hash) == 64

    docx_bytes = make_sample_docx(["Empresa Alfa provee servicios al Proyecto X."])
    v_docx = validate_document_upload("Informe_Tecnico.docx", docx_bytes)
    assert v_docx.extension == "docx"
    assert "wordprocessingml" in v_docx.verified_mime_type

    v_md = validate_document_upload("Notas.md", b"# Resumen\n\nTexto valido UTF-8.")
    assert v_md.extension == "md"
    assert v_md.verified_mime_type == "text/markdown"


def test_file_validator_blocks_spoofed_and_malicious_files() -> None:
    # Executable disguised as PDF
    with pytest.raises(ValidationError):
        validate_document_upload("malware.pdf", b"MZ\x90\x00\x03\x00fake_exe_payload")

    # Unsupported executable extension
    with pytest.raises(ValidationError):
        validate_document_upload("script.exe", b"MZ\x90\x00")

    # Plain ZIP disguised as DOCX without OOXML structure
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("evil.txt", "hello")
    with pytest.raises(ValidationError):
        validate_document_upload("fake.docx", buf.getvalue())

    # High compression ratio ZIP bomb disguised as DOCX
    with pytest.raises(ValidationError):
        validate_document_upload("bomb.docx", make_zip_bomb_docx())

    # Path traversal inside ZIP entry
    buf_trav = io.BytesIO()
    with zipfile.ZipFile(buf_trav, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w:document/>")
        zf.writestr("../../etc/passwd", "root:x:0:0")
    with pytest.raises(ValidationError):
        validate_document_upload("traversal.docx", buf_trav.getvalue())

    # Binary null bytes disguised as TXT
    with pytest.raises(ValidationError):
        validate_document_upload("binary.txt", b"hello\x00world")


def test_isolated_storage_blocks_path_traversal(tmp_path: Path) -> None:
    storage = IsolatedFileStorage(root=tmp_path)
    ws_id = uuid.uuid4()
    key = storage.save_document_bytes(workspace_id=ws_id, extension="txt", content=b"evidencia")
    assert storage.read_bytes(key) == b"evidencia"
    assert sanitize_filename("../../secret/doc.pdf") == "doc.pdf"

    with pytest.raises(ForbiddenError):
        storage.read_bytes("../../etc/passwd")
