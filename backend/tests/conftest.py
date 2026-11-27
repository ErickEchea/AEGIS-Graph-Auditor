"""Shared pytest fixtures and synthetic document generators (PDF, DOCX, ZIP-bomb)."""

from __future__ import annotations

import io
import zipfile
from collections.abc import AsyncGenerator

import docx as python_docx
import fitz
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.database import close_db_engines
from app.integrations.neo4j.client import close_neo4j_driver
from app.integrations.redis_client import close_redis_client
from app.main import app


def make_sample_pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 545, 780), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def make_sample_docx(paragraphs: list[str]) -> bytes:
    doc = python_docx.Document()
    doc.add_heading("Contrato de Servicios", level=1)
    for para in paragraphs:
        doc.add_paragraph(para)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_zip_bomb_docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "A" * (12 * 1024 * 1024))  # Compresses > 1000:1
    return buf.getvalue()


@pytest_asyncio.fixture
async def api_client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await close_redis_client()
    await close_neo4j_driver()
    await close_db_engines()
