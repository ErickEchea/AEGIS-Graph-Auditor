"""Isolated persistent file storage with randomized UUID keys and path-traversal guards."""

from __future__ import annotations

import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, NotFoundError


class IsolatedFileStorage:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or get_settings().storage_root_path).resolve()
        for sub in ("documents", "reports", "temp"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, relative_key: str) -> Path:
        candidate = (self.root / relative_key).resolve()
        if not candidate.is_relative_to(self.root):
            raise ForbiddenError("Path traversal attempt blocked.", code="PATH_TRAVERSAL_BLOCKED")
        return candidate

    def save_document_bytes(
        self,
        *,
        workspace_id: uuid.UUID,
        extension: str,
        content: bytes,
    ) -> str:
        safe_ext = extension.lower().strip(".")
        relative_key = f"documents/{workspace_id}/{uuid.uuid4()}.{safe_ext}"
        target = self._safe_resolve(relative_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_suffix(f".{safe_ext}.tmp")
        tmp_path.write_bytes(content)
        tmp_path.replace(target)
        return relative_key

    def save_report_bytes(
        self,
        *,
        workspace_id: uuid.UUID,
        report_id: uuid.UUID,
        content: bytes,
    ) -> str:
        relative_key = f"reports/{workspace_id}/{report_id}.pdf"
        target = self._safe_resolve(relative_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_suffix(".pdf.tmp")
        tmp_path.write_bytes(content)
        tmp_path.replace(target)
        return relative_key

    def read_bytes(self, relative_key: str) -> bytes:
        path = self._safe_resolve(relative_key)
        if not path.is_file():
            raise NotFoundError("Stored file could not be located.")
        return path.read_bytes()

    def get_file_path(self, relative_key: str) -> Path:
        path = self._safe_resolve(relative_key)
        if not path.is_file():
            raise NotFoundError("Stored file could not be located.")
        return path

    def delete_file(self, relative_key: str) -> bool:
        path = self._safe_resolve(relative_key)
        if path.is_file():
            path.unlink()
            return True
        return False
