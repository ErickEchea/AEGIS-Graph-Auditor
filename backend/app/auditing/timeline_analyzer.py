"""Temporal & Chronological Timeline Analyzer extracting verified dates, expirations, and anomalies."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.schemas.auditing import TimelineEventOut

_ISO_DATE_RE = re.compile(r"\b(19\d{2}|20\d{2})[-/](0[1-9]|1[0-2])[-/](0[1-9]|[12]\d|3[01])\b")
_DMY_DATE_RE = re.compile(r"\b(0[1-9]|[12]\d|3[01])[-/](0[1-9]|1[0-2])[-/](19\d{2}|20\d{2})\b")
_SPANISH_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
_SPANISH_DATE_RE = re.compile(
    r"\b([0-3]?\d)\s+de\s+(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)\s+de\s+(19\d{2}|20\d{2})\b",
    re.I,
)


def parse_date_to_iso(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    m = _ISO_DATE_RE.search(s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    m = _DMY_DATE_RE.search(s)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    m = _SPANISH_DATE_RE.search(s)
    if m:
        month = _SPANISH_MONTHS.get(m.group(2).lower())
        if month:
            try:
                return date(int(m.group(3)), month, int(m.group(1))).isoformat()
            except ValueError:
                return None
    return None


def extract_all_dates_from_text(text: str) -> list[tuple[str, str]]:
    """Returns list of (iso_date, raw_match) preserving order without duplicates."""
    hits: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern in (_ISO_DATE_RE, _DMY_DATE_RE, _SPANISH_DATE_RE):
        for m in pattern.finditer(text):
            iso = parse_date_to_iso(m.group(0))
            if iso and iso not in seen:
                seen.add(iso)
                hits.append((iso, m.group(0)))
    return hits


def build_timeline_from_graph(
    *,
    claims: list[dict[str, Any]],
    chunks: list[dict[str, Any]],
) -> tuple[list[TimelineEventOut], list[dict[str, Any]]]:
    """Builds a verified chronological timeline and detects inverted date windows (expiry < effective)."""
    events: list[TimelineEventOut] = []
    anomalies: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    # 1. Structured claim dates (highest fidelity)
    for cl in claims:
        eff_iso = parse_date_to_iso(cl.get("effective_date"))
        exp_iso = parse_date_to_iso(cl.get("expiry_date"))
        ents = [str(cl["subject_name"]), str(cl["object_name"])]

        if eff_iso and exp_iso and exp_iso < eff_iso:
            anomalies.append(
                {
                    "type": "inverted_date_range",
                    "severity": "high",
                    "title": f"Vigencia invertida en {cl['subject_name']}",
                    "description": (
                        f"La fecha de vencimiento ({exp_iso}) es anterior a la fecha de inicio ({eff_iso}) "
                        f"en {cl['filename']} (pág. {cl['page_start']})."
                    ),
                    "document_id": str(cl["document_id"]),
                    "filename": str(cl["filename"]),
                    "page_start": int(cl.get("page_start") or 1),
                    "quote": str(cl.get("quote") or "")[:350],
                }
            )

        for iso_val, raw_val, kind, prefix in (
            (eff_iso, cl.get("effective_date"), "effective_date", "Inicio / Vigencia"),
            (exp_iso, cl.get("expiry_date"), "expiry_date", "Vencimiento / Límite"),
        ):
            if not iso_val:
                continue
            key = (iso_val, str(cl["document_id"]), kind)
            if key in seen:
                continue
            seen.add(key)
            events.append(
                TimelineEventOut(
                    date_iso=iso_val,
                    date_raw=str(raw_val or iso_val),
                    event_kind=kind,
                    title=f"{prefix}: {cl['subject_name']} ({cl['predicate']})",
                    description=str(cl.get("summary_text") or f"{cl['subject_name']} → {cl['object_name']}"),
                    entities_involved=ents,
                    document_id=str(cl["document_id"]),
                    document_version_id=str(cl.get("document_version_id") or ""),
                    filename=str(cl["filename"]),
                    page_start=int(cl.get("page_start") or 1),
                    quote=str(cl.get("quote") or "")[:360],
                    claim_id=str(cl["claim_id"]),
                )
            )

    # 2. Explicit dates mentioned inside active chunks (captures dates even when LLM didn't populate effective_date)
    for ch in chunks:
        text = str(ch.get("text") or "")
        dates_found = extract_all_dates_from_text(text)
        if not dates_found:
            continue
        ents = [str(e) for e in (ch.get("mentioned_entities") or []) if e][:6]
        sec = str(ch.get("section_title") or "Documento")

        for iso_val, raw_val in dates_found:
            # Skip if already captured from a structured claim on the same document & date
            if (iso_val, str(ch["document_id"]), "effective_date") in seen or (
                iso_val,
                str(ch["document_id"]),
                "expiry_date",
            ) in seen:
                continue
            key = (iso_val, str(ch["document_id"]), "document_date")
            if key in seen:
                continue
            seen.add(key)
            low = text.lower()
            kind = (
                "expiry_date"
                if any(w in low for w in ("hasta el", "vence", "vencimiento", "expira", "fecha límite"))
                and iso_val == max(d[0] for d in dates_found)
                else "document_date"
            )
            events.append(
                TimelineEventOut(
                    date_iso=iso_val,
                    date_raw=raw_val,
                    event_kind=kind,
                    title=f"{sec} — {ch['filename']}",
                    description=text[:200].strip(),
                    entities_involved=ents,
                    document_id=str(ch["document_id"]),
                    document_version_id=str(ch.get("document_version_id") or ""),
                    filename=str(ch["filename"]),
                    page_start=int(ch.get("page_start") or 1),
                    quote=text[:360].strip(),
                    claim_id=None,
                )
            )

    events.sort(key=lambda e: (e.date_iso, e.filename, e.page_start))
    return events[:120], anomalies
