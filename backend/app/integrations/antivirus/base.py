"""Pluggable antivirus scanning port (Noop default + ClamAV INSTREAM adapter)."""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError, ValidationError


@dataclass(frozen=True)
class AntivirusScanResult:
    clean: bool
    engine: str
    signature: str | None = None


class AntivirusPort(Protocol):
    def scan_bytes(self, content: bytes) -> AntivirusScanResult: ...


class NoopAntivirusAdapter:
    def scan_bytes(self, content: bytes) -> AntivirusScanResult:  # noqa: ARG002
        return AntivirusScanResult(clean=True, engine="disabled")


class ClamAVAdapter:
    def __init__(self, host: str, port: int, timeout: float = 15.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout

    def scan_bytes(self, content: bytes) -> AntivirusScanResult:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.sendall(b"zINSTREAM\0")
                chunk_size = 65536
                for idx in range(0, len(content), chunk_size):
                    chunk = content[idx : idx + chunk_size]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                sock.sendall(struct.pack("!I", 0))
                reply = sock.recv(4096).decode("utf-8", errors="replace").strip("\x00\r\n ")
        except OSError as exc:
            raise ServiceUnavailableError(
                "Antivirus service (ClamAV) is unreachable.", code="ANTIVIRUS_UNAVAILABLE"
            ) from exc

        if reply.endswith("OK"):
            return AntivirusScanResult(clean=True, engine="clamav")
        if "FOUND" in reply:
            sig = reply.split(":", 1)[-1].replace("FOUND", "").strip()
            raise ValidationError(
                f"Uploaded file rejected by antivirus scanner ({sig}).",
                code="MALWARE_DETECTED",
            )
        raise ServiceUnavailableError(
            f"Unexpected antivirus scanner response: {reply}", code="ANTIVIRUS_ERROR"
        )


def get_antivirus_adapter() -> AntivirusPort:
    settings = get_settings()
    if settings.antivirus_provider == "clamav":
        return ClamAVAdapter(settings.clamav_host, settings.clamav_port)
    return NoopAntivirusAdapter()
