"""Document upload security validator: magic bytes, OOXML integrity, anti-ZIP-bomb, SHA-256."""

from __future__ import annotations

import hashlib
import io
import os
import re
import zipfile
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.exceptions import PayloadTooLargeError, ValidationError

ALLOWED_EXTENSIONS: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "md": "text/markdown",
}

_MAX_ZIP_ENTRIES = 2000
_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9._\-\sáéíóúÁÉÍÓÚñÑüÜ()]")


@dataclass(frozen=True)
class ValidatedUpload:
    sanitized_filename: str
    extension: str
    verified_mime_type: str
    size_bytes: int
    sha256_hash: str


def sanitize_filename(raw_filename: str) -> str:
    base = os.path.basename(raw_filename or "").strip()
    base = base.replace("\x00", "")
    cleaned = _FILENAME_SAFE_RE.sub("_", base).strip(". ")
    if not cleaned:
        raise ValidationError("Invalid or empty filename.")
    if len(cleaned) > 240:
        stem, dot, ext = cleaned.rpartition(".")
        cleaned = f"{stem[:220]}{dot}{ext}" if dot else cleaned[:240]
    return cleaned


def _extract_extension(filename: str) -> str:
    if "." not in filename:
        raise ValidationError("File must have an allowed extension (pdf, docx, txt, md).")
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file extension '.{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )
    return ext


def _validate_pdf_signature(content: bytes) -> str:
    head = content[:1024]
    if b"%PDF-" not in head[:16]:
        raise ValidationError(
            "File signature mismatch: declared PDF does not contain a valid %PDF- header."
        )
    if b"%%EOF" not in content[-4096:] and len(content) > 64:
        # Some linearized PDFs have trailing bytes after %%EOF; check broader tail
        if b"%%EOF" not in content[-16384:]:
            raise ValidationError("Corrupted or truncated PDF file (missing %%EOF trailer).")
    return ALLOWED_EXTENSIONS["pdf"]


def _validate_docx_signature(
    content: bytes, *, max_uncompressed_bytes: int, max_ratio: int
) -> str:
    if not content.startswith(b"PK\x03\x04"):
        raise ValidationError(
            "File signature mismatch: declared DOCX is not a valid ZIP/OOXML container."
        )
    try:
        with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                raise ValidationError("DOCX archive contains an excessive number of entries.")

            names = set()
            total_uncompressed = 0
            compressed_total = max(len(content), 1)
            for info in infos:
                # Path traversal protection inside archive entries
                if info.filename.startswith("/") or ".." in info.filename.split("/"):
                    raise ValidationError("Malicious path traversal detected inside DOCX archive.")
                names.add(info.filename)
                total_uncompressed += max(info.file_size, 0)
                if total_uncompressed > max_uncompressed_bytes:
                    raise PayloadTooLargeError(
                        "DOCX uncompressed content exceeds safety limit (potential ZIP bomb)."
                    )
                if info.compress_size > 0 and (info.file_size / info.compress_size) > max_ratio:
                    raise ValidationError(
                        "Suspicious compression ratio detected inside DOCX archive (potential ZIP bomb)."
                    )
            if (total_uncompressed / compressed_total) > max_ratio:
                raise ValidationError(
                    "Overall DOCX compression ratio exceeds security threshold (potential ZIP bomb)."
                )
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise ValidationError(
                    "ZIP archive is not a valid Word DOCX document (missing OOXML core parts)."
                )
    except zipfile.BadZipFile as exc:
        raise ValidationError("Corrupted or invalid DOCX archive.") from exc

    return ALLOWED_EXTENSIONS["docx"]


def _validate_text_signature(content: bytes, ext: str) -> str:
    # Reject binary executables or null-byte payloads disguised as .txt/.md
    if b"\x00" in content[:8192]:
        raise ValidationError("Binary content detected inside text/markdown upload.")
    if content.startswith((b"MZ", b"\x7fELF", b"%PDF-", b"PK\x03\x04")):
        raise ValidationError("Executable or archive binary signature disguised as text file.")
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        try:
            content.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise ValidationError("Text document encoding could not be decoded safely.") from exc
    return ALLOWED_EXTENSIONS[ext]


def validate_document_upload(raw_filename: str, content: bytes) -> ValidatedUpload:
    settings = get_settings()
    sanitized = sanitize_filename(raw_filename)
    ext = _extract_extension(sanitized)

    size_bytes = len(content)
    if size_bytes == 0:
        raise ValidationError("Uploaded file is empty.")
    if size_bytes > settings.max_upload_size_bytes:
        raise PayloadTooLargeError(
            f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB."
        )

    if ext == "pdf":
        verified_mime = _validate_pdf_signature(content)
    elif ext == "docx":
        verified_mime = _validate_docx_signature(
            content,
            max_uncompressed_bytes=settings.max_extracted_zip_size_mb * 1024 * 1024,
            max_ratio=settings.max_zip_compression_ratio,
        )
    else:
        verified_mime = _validate_text_signature(content, ext)

    sha256_hash = hashlib.sha256(content).hexdigest()
    return ValidatedUpload(
        sanitized_filename=sanitized,
        extension=ext,
        verified_mime_type=verified_mime,
        size_bytes=size_bytes,
        sha256_hash=sha256_hash,
    )
