"""Deterministic enterprise PDF Audit Report generator using ReportLab (ADR-011)."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas.auditing import ANALYTICAL_SIGNAL_DISCLAIMER

_NAVY = colors.HexColor("#0B1220")
_INDIGO = colors.HexColor("#4F46E5")
_CYAN = colors.HexColor("#0891B2")
_SLATE_DARK = colors.HexColor("#1E293B")
_SLATE_MUTED = colors.HexColor("#64748B")
_SLATE_BG = colors.HexColor("#F8FAFC")
_BORDER = colors.HexColor("#CBD5E1")
_AMBER_BG = colors.HexColor("#FFFBEB")
_AMBER_BORDER = colors.HexColor("#F59E0B")


def _safe(text: Any, max_len: int = 600) -> str:
    raw = str(text if text is not None else "—").strip()
    if len(raw) > max_len:
        raw = raw[: max_len - 1] + "…"
    return escape(raw)


def _header_footer(canvas: Any, doc: Any, report_title: str) -> None:
    canvas.saveState()
    width, height = A4
    # Subtle top bar
    canvas.setStrokeColor(_BORDER)
    canvas.setLineWidth(0.6)
    canvas.line(18 * mm, height - 15 * mm, width - 18 * mm, height - 15 * mm)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.setFillColor(_INDIGO)
    canvas.drawString(18 * mm, height - 13 * mm, "AEGIS GRAPH AUDITOR")
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(_SLATE_MUTED)
    canvas.drawRightString(width - 18 * mm, height - 13 * mm, report_title[:68])

    # Footer
    canvas.line(18 * mm, 14 * mm, width - 18 * mm, 14 * mm)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(_SLATE_MUTED)
    canvas.drawString(
        18 * mm,
        9.5 * mm,
        "Informe analítico generado localmente • Señales basadas en evidencias, no equivalencia jurídica",
    )
    canvas.drawRightString(width - 18 * mm, 9.5 * mm, f"Página {doc.page}")
    canvas.restoreState()


def build_audit_report_pdf(payload: dict[str, Any]) -> bytes:
    """Renders a structured enterprise PDF audit report and returns raw PDF bytes."""
    buf = io.BytesIO()
    report_title = str(payload.get("title") or "Informe de Auditoría Documental")

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=22 * mm,
        bottomMargin=20 * mm,
        title=report_title,
        author="AEGIS GRAPH AUDITOR",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AegisTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=19,
        leading=23,
        textColor=colors.white,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "AegisSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#CBD5E1"),
    )
    h2_style = ParagraphStyle(
        "AegisH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12.5,
        leading=16,
        textColor=_NAVY,
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "AegisBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=_SLATE_DARK,
        spaceAfter=5,
    )
    cell_style = ParagraphStyle(
        "AegisCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10.5,
        textColor=_SLATE_DARK,
    )
    cell_bold = ParagraphStyle(
        "AegisCellBold",
        parent=cell_style,
        fontName="Helvetica-Bold",
    )
    disclaimer_style = ParagraphStyle(
        "AegisDisclaimer",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#78350F"),
    )

    story: list[Any] = []
    generated_at = payload.get("generated_at") or datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    workspace_name = payload.get("workspace_name") or "Espacio de trabajo"
    project_name = payload.get("project_name") or "Todos los proyectos del espacio"
    llm_model = payload.get("llm_model") or "ollama-local"
    embedding_model = payload.get("embedding_model") or "bge-m3"
    report_type = payload.get("report_type") or "executive_audit"

    # 1. Cover Banner
    banner_table = Table(
        [
            [Paragraph(f"<b>{_safe(report_title, 180)}</b>", title_style)],
            [
                Paragraph(
                    f"Espacio: {_safe(workspace_name)}  |  Ámbito: {_safe(project_name)}<br/>"
                    f"Tipo: {_safe(report_type)}  |  Generado: {_safe(generated_at)}  |  Autor: {_safe(payload.get('generated_by_name'))}",
                    subtitle_style,
                )
            ],
        ],
        colWidths=[174 * mm],
    )
    banner_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _NAVY),
                ("TOPPADDING", (0, 0), (-1, 0), 14),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 14),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
            ]
        )
    )
    story.append(banner_table)
    story.append(Spacer(1, 6 * mm))

    # 2. Executive KPI Summary
    docs_list: list[dict[str, Any]] = payload.get("documents") or []
    entities_list: list[dict[str, Any]] = payload.get("entities") or []
    claims_list: list[dict[str, Any]] = payload.get("claims") or []
    findings_list: list[dict[str, Any]] = payload.get("findings") or []
    queries_list: list[dict[str, Any]] = payload.get("queries") or []
    timeline_list: list[dict[str, Any]] = payload.get("timeline") or []

    story.append(Paragraph("1. Resumen Ejecutivo", h2_style))
    kpi_data = [
        [
            Paragraph("<b>Documentos analizados</b>", cell_bold),
            Paragraph("<b>Entidades canónicas</b>", cell_bold),
            Paragraph("<b>Relaciones verificadas</b>", cell_bold),
            Paragraph("<b>Hallazgos auditados</b>", cell_bold),
        ],
        [
            Paragraph(f"<font size=13 color='#4F46E5'><b>{len(docs_list)}</b></font>", cell_style),
            Paragraph(f"<font size=13 color='#0891B2'><b>{len(entities_list)}</b></font>", cell_style),
            Paragraph(f"<font size=13 color='#059669'><b>{len(claims_list)}</b></font>", cell_style),
            Paragraph(f"<font size=13 color='#D97706'><b>{len(findings_list)}</b></font>", cell_style),
        ],
    ]
    kpi_table = Table(kpi_data, colWidths=[43.5 * mm] * 4)
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _SLATE_BG),
                ("GRID", (0, 0), (-1, -1), 0.5, _BORDER),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 4 * mm))

    story.append(
        Paragraph(
            f"Este informe consolida el análisis documental trazable del espacio <b>{_safe(workspace_name)}</b> "
            f"mediante recuperación híbrida <b>GraphRAG</b> (similitud semántica vectorial sobre Neo4j con "
            f"<b>{_safe(embedding_model)}</b>, búsqueda léxica full-text Lucene, recorrido acotado de grafo sobre "
            f"nodos reificados <i>:Claim</i> y fusión Reciprocal Rank Fusion RRF) y generación local con "
            f"<b>{_safe(llm_model)}</b>. Toda referencia incluida ha sido contrastada contra documentos activos.",
            body_style,
        )
    )

    # 3. Analyzed Documents
    story.append(Paragraph("2. Documentos Analizados y Procedencia", h2_style))
    if not docs_list:
        story.append(Paragraph("No existen documentos activos en el ámbito seleccionado.", body_style))
    else:
        doc_rows = [
            [
                Paragraph("<b>Archivo</b>", cell_bold),
                Paragraph("<b>Tipo</b>", cell_bold),
                Paragraph("<b>Estado</b>", cell_bold),
                Paragraph("<b>Págs.</b>", cell_bold),
                Paragraph("<b>SHA-256 (prefijo)</b>", cell_bold),
            ]
        ]
        for d in docs_list[:40]:
            doc_rows.append(
                [
                    Paragraph(_safe(d.get("filename"), 70), cell_style),
                    Paragraph(_safe(d.get("classification"), 24), cell_style),
                    Paragraph(_safe(d.get("status"), 18), cell_style),
                    Paragraph(_safe(d.get("page_count") or "—", 8), cell_style),
                    Paragraph(f"<font name='Courier' size=7>{_safe(str(d.get('sha256_hash') or '')[:16])}</font>", cell_style),
                ]
            )
        t_docs = Table(doc_rows, colWidths=[66 * mm, 26 * mm, 26 * mm, 16 * mm, 40 * mm], repeatRows=1)
        t_docs.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _SLATE_BG]),
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        # Re-color header paragraphs white
        for i in range(5):
            t_docs._cellvalues[0][i] = Paragraph(
                f"<font color='white'><b>{['Archivo', 'Tipo', 'Estado', 'Págs.', 'SHA-256 (prefijo)'][i]}</b></font>",
                cell_bold,
            )
        story.append(t_docs)

    # 4. Main Entities
    story.append(Paragraph("3. Entidades Principales Identificadas", h2_style))
    if not entities_list:
        story.append(Paragraph("No se encontraron entidades activas indexadas.", body_style))
    else:
        ent_rows = [
            [
                Paragraph("<font color='white'><b>Entidad canónica</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Tipo</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Documentos</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Menciones</b></font>", cell_bold),
            ]
        ]
        for e in entities_list[:30]:
            ent_rows.append(
                [
                    Paragraph(_safe(e.get("canonical_name"), 90), cell_style),
                    Paragraph(_safe(e.get("entity_type"), 24), cell_style),
                    Paragraph(str(e.get("document_count") or 0), cell_style),
                    Paragraph(str(e.get("mention_count") or 0), cell_style),
                ]
            )
        t_ents = Table(ent_rows, colWidths=[88 * mm, 38 * mm, 24 * mm, 24 * mm], repeatRows=1)
        t_ents.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _INDIGO),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _SLATE_BG]),
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ]
            )
        )
        story.append(t_ents)

    # 5. Key Verified Relationships
    story.append(Paragraph("4. Relaciones Clave Descubiertas (:Claim)", h2_style))
    if not claims_list:
        story.append(Paragraph("No existen relaciones verificadas en el ámbito seleccionado.", body_style))
    else:
        rel_rows = [
            [
                Paragraph("<font color='white'><b>Sujeto</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Predicado</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Objeto</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Conf.</b></font>", cell_bold),
            ]
        ]
        for cl in claims_list[:30]:
            conf_pct = f"{round(float(cl.get('confidence') or 0) * 100)}%"
            rel_rows.append(
                [
                    Paragraph(_safe(cl.get("subject_name"), 60), cell_style),
                    Paragraph(f"<font name='Courier' size=7.5>{_safe(cl.get('predicate'), 30)}</font>", cell_style),
                    Paragraph(_safe(cl.get("object_name"), 70), cell_style),
                    Paragraph(conf_pct, cell_style),
                ]
            )
        t_rels = Table(rel_rows, colWidths=[50 * mm, 38 * mm, 68 * mm, 18 * mm], repeatRows=1)
        t_rels.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _CYAN),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _SLATE_BG]),
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ]
            )
        )
        story.append(t_rels)

    # 6. Findings, Clause Comparisons & Inconsistencies
    story.append(Paragraph("5. Hallazgos de Auditoría, Inconsistencias y Conexiones Ocultas", h2_style))
    evidence_collector: list[dict[str, Any]] = []
    if not findings_list:
        story.append(
            Paragraph(
                "No se registran hallazgos de auditoría abiertos o confirmados en este ámbito.",
                body_style,
            )
        )
    else:
        for idx, f in enumerate(findings_list[:30], start=1):
            sev = str(f.get("severity") or "medium").upper()
            ftype = str(f.get("finding_type") or "")
            story.append(
                Paragraph(
                    f"<b>{idx}. [{_safe(sev)}] {_safe(f.get('title'), 180)}</b> "
                    f"<font color='#64748B'>({_safe(ftype)} • estado: {_safe(f.get('status'))} • "
                    f"confianza: {round(float(f.get('confidence_score') or 0) * 100)}%)</font>",
                    body_style,
                )
            )
            story.append(Paragraph(_safe(f.get("summary"), 600), cell_style))
            for ev in (f.get("evidences_json") or [])[:4]:
                evidence_collector.append(
                    {
                        "source": f"Hallazgo #{idx}",
                        "filename": ev.get("filename") or "Documento",
                        "page": ev.get("page_start") or 1,
                        "quote": ev.get("quote") or "",
                    }
                )
            story.append(Spacer(1, 2.5 * mm))

    # 7. Selected GraphRAG Query Runs (if requested)
    if queries_list:
        story.append(Paragraph("6. Consultas GraphRAG Incluidas", h2_style))
        for q in queries_list[:10]:
            story.append(Paragraph(f"<b>Pregunta:</b> {_safe(q.get('question'), 300)}", body_style))
            story.append(Paragraph(f"<b>Respuesta verificada:</b> {_safe(q.get('answer'), 900)}", cell_style))
            for cit in (q.get("citations") or [])[:5]:
                evidence_collector.append(
                    {
                        "source": f"Cita [{cit.get('citation_label')}]",
                        "filename": cit.get("filename") or "Documento",
                        "page": cit.get("page_start") or 1,
                        "quote": cit.get("quote_excerpt") or "",
                    }
                )
            story.append(Spacer(1, 3 * mm))

    # 8. Timeline Events (optional)
    if timeline_list:
        story.append(Paragraph("7. Línea Temporal de Hitos y Vigencias", h2_style))
        tl_rows = [
            [
                Paragraph("<font color='white'><b>Fecha ISO</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Evento / Cláusula</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Documento (Pág.)</b></font>", cell_bold),
            ]
        ]
        for ev in timeline_list[:25]:
            tl_rows.append(
                [
                    Paragraph(f"<font name='Courier' size=8>{_safe(ev.get('date_iso'), 12)}</font>", cell_style),
                    Paragraph(_safe(ev.get("title"), 95), cell_style),
                    Paragraph(f"{_safe(ev.get('filename'), 40)} (p.{ev.get('page_start', 1)})", cell_style),
                ]
            )
        t_tl = Table(tl_rows, colWidths=[26 * mm, 96 * mm, 52 * mm], repeatRows=1)
        t_tl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _SLATE_DARK),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _SLATE_BG]),
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t_tl)

    # 9. Verifiable Evidence Appendix
    # Also include quotes from key claims if evidence_collector is short
    for cl in claims_list[:12]:
        if cl.get("quote"):
            evidence_collector.append(
                {
                    "source": f"{cl.get('subject_name')} ({cl.get('predicate')})",
                    "filename": cl.get("filename") or "Documento",
                    "page": cl.get("page_start") or 1,
                    "quote": cl.get("quote") or "",
                }
            )

    story.append(Paragraph("8. Referencias Documentales y Evidencias Verificables", h2_style))
    if not evidence_collector:
        story.append(Paragraph("No se adjuntaron citas textuales en este informe.", body_style))
    else:
        ev_rows = [
            [
                Paragraph("<font color='white'><b>Origen</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Documento / Pág.</b></font>", cell_bold),
                Paragraph("<font color='white'><b>Cita textual verificada</b></font>", cell_bold),
            ]
        ]
        for ev in evidence_collector[:35]:
            ev_rows.append(
                [
                    Paragraph(_safe(ev["source"], 40), cell_style),
                    Paragraph(f"{_safe(ev['filename'], 36)} (p.{ev['page']})", cell_style),
                    Paragraph(f"<i>“{_safe(ev['quote'], 220)}”</i>", cell_style),
                ]
            )
        t_ev = Table(ev_rows, colWidths=[34 * mm, 46 * mm, 94 * mm], repeatRows=1)
        t_ev.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _SLATE_BG]),
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(t_ev)

    # 10. Limitations & Non-Legal Certification Disclaimer
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph("9. Limitaciones del Análisis y Aviso de Responsabilidad", h2_style))
    disc_box = Table(
        [
            [
                Paragraph(
                    f"<b>Aviso obligatorio:</b> {_safe(ANALYTICAL_SIGNAL_DISCLAIMER, 500)}<br/><br/>"
                    "Los resultados cubren únicamente los documentos activos e indexados en el espacio de trabajo "
                    "autorizado en el momento de la generación. Páginas escaneadas ilegibles o documentos pendientes "
                    "de ingesta no se reflejan hasta completar su procesamiento.",
                    disclaimer_style,
                )
            ]
        ],
        colWidths=[174 * mm],
    )
    disc_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _AMBER_BG),
                ("BOX", (0, 0), (-1, -1), 0.8, _AMBER_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(disc_box)

    doc.build(
        story,
        onFirstPage=lambda c, d: _header_footer(c, d, report_title),
        onLaterPages=lambda c, d: _header_footer(c, d, report_title),
    )
    return buf.getvalue()
