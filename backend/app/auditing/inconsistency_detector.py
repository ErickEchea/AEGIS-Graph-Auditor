"""Cross-document Inconsistency Detector linking >= 2 opposing verified documentary evidences."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.models.enums import FindingSeverity, FindingType

_PERCENT_RE = re.compile(r"\b(\d+(?:[.,]\d+)?)\s*%")
_MONEY_RE = re.compile(
    r"(?:(USD|EUR|MXN|COP|PEN|\$|€)\s*(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)|"
    r"(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(USD|EUR|MXN|COP|PEN|d[óo]lares|euros))",
    re.I,
)
_DAYS_RE = re.compile(r"\b(\d+)\s*d[íi]as?(?:\s*(?:h[áa]biles|naturales|calendario))?\b", re.I)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_DMY_DATE_RE = re.compile(r"\b(\d{2})/(\d{2})/(20\d{2})\b")


@dataclass
class DetectedFindingDraft:
    finding_type: FindingType
    severity: FindingSeverity
    title: str
    summary: str
    confidence_score: float
    analysis_json: dict[str, Any] = field(default_factory=dict)
    evidences_json: list[dict[str, Any]] = field(default_factory=list)


def _parse_number(raw: str) -> float | None:
    cleaned = raw.strip()
    # Handle 150,000.00 vs 150.000,00 vs 5,5
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 3:
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _extract_dates_iso(text: str) -> list[str]:
    dates: list[str] = []
    for m in _ISO_DATE_RE.finditer(text):
        dates.append(m.group(1))
    for m in _DMY_DATE_RE.finditer(text):
        dates.append(f"{m.group(3)}-{m.group(2)}-{m.group(1)}")
    return list(dict.fromkeys(dates))


def _evidence_dict(row: dict[str, Any], side: str) -> dict[str, Any]:
    return {
        "document_id": str(row["document_id"]),
        "document_version_id": str(row.get("document_version_id") or ""),
        "filename": str(row["filename"]),
        "page_start": int(row.get("page_start") or 1),
        "page_end": int(row.get("page_end") or row.get("page_start") or 1),
        "chunk_id": str(row.get("chunk_id") or ""),
        "claim_id": str(row["claim_id"]) if row.get("claim_id") else None,
        "quote": str(row.get("quote") or row.get("text") or "")[:450],
        "side": side,
    }


def detect_inconsistencies_from_records(
    *,
    claims: list[dict[str, Any]],
    entity_chunks: list[dict[str, Any]],
) -> list[DetectedFindingDraft]:
    """Deterministically identifies conflicting amounts, percentages, deadlines, and dates across active documents."""
    drafts: list[DetectedFindingDraft] = []
    seen_keys: set[tuple[str, ...]] = set()

    # 1. Check structured :Claim contradictions grouped by (subject_id, predicate)
    claims_by_sp: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for cl in claims:
        key = (str(cl["subject_id"]), str(cl["predicate"]).upper())
        claims_by_sp[key].append(cl)

    for (subj_id, pred), group in claims_by_sp.items():
        if len(group) < 2:
            continue

        # 1a. Conflicting structured monetary amounts across distinct documents
        amount_rows = [r for r in group if r.get("amount_value") is not None]
        if len(amount_rows) >= 2:
            for i in range(len(amount_rows)):
                for j in range(i + 1, len(amount_rows)):
                    a, b = amount_rows[i], amount_rows[j]
                    if str(a["document_id"]) == str(b["document_id"]):
                        continue
                    va, vb = float(a["amount_value"]), float(b["amount_value"])
                    if abs(va - vb) > max(0.01, 0.005 * max(abs(va), abs(vb))):
                        dedup = ("claim_amount", subj_id, pred, *sorted([str(a["document_id"]), str(b["document_id"])]))
                        if dedup in seen_keys:
                            continue
                        seen_keys.add(dedup)
                        cur_a = a.get("amount_currency") or ""
                        cur_b = b.get("amount_currency") or ""
                        drafts.append(
                            DetectedFindingDraft(
                                finding_type=FindingType.INCONSISTENCY,
                                severity=FindingSeverity.HIGH,
                                title=f"Discrepancia económica en {a['subject_name']} ({pred})",
                                summary=(
                                    f"Se registran montos divergentes para «{a['subject_name']}» ({pred}): "
                                    f"{va:,.2f} {cur_a} en {a['filename']} (pág. {a['page_start']}) frente a "
                                    f"{vb:,.2f} {cur_b} en {b['filename']} (pág. {b['page_start']})."
                                ),
                                confidence_score=round(min(float(a.get("confidence", 0.85)), float(b.get("confidence", 0.85))), 3),
                                analysis_json={
                                    "category": "monetary_amount",
                                    "entity_id": subj_id,
                                    "entity_name": a["subject_name"],
                                    "predicate": pred,
                                    "value_a": f"{va} {cur_a}".strip(),
                                    "value_b": f"{vb} {cur_b}".strip(),
                                },
                                evidences_json=[_evidence_dict(a, "A"), _evidence_dict(b, "B")],
                            )
                        )

        # 1b. Conflicting effective_date / expiry_date across distinct documents
        for date_field, label in (("expiry_date", "fecha de vencimiento"), ("effective_date", "fecha de vigencia")):
            dated = [r for r in group if r.get(date_field)]
            for i in range(len(dated)):
                for j in range(i + 1, len(dated)):
                    a, b = dated[i], dated[j]
                    if str(a["document_id"]) == str(b["document_id"]):
                        continue
                    da, db = str(a[date_field]).strip(), str(b[date_field]).strip()
                    if da != db:
                        dedup = ("claim_date", subj_id, pred, date_field, *sorted([str(a["document_id"]), str(b["document_id"])]))
                        if dedup in seen_keys:
                            continue
                        seen_keys.add(dedup)
                        drafts.append(
                            DetectedFindingDraft(
                                finding_type=FindingType.TEMPORAL_CONFLICT,
                                severity=FindingSeverity.HIGH,
                                title=f"Contradicción de {label} en {a['subject_name']}",
                                summary=(
                                    f"Existen {label}s contradictorias para «{a['subject_name']}» ({pred}): "
                                    f"{da} en {a['filename']} (pág. {a['page_start']}) frente a "
                                    f"{db} en {b['filename']} (pág. {b['page_start']})."
                                ),
                                confidence_score=0.88,
                                analysis_json={
                                    "category": date_field,
                                    "entity_id": subj_id,
                                    "entity_name": a["subject_name"],
                                    "predicate": pred,
                                    "value_a": da,
                                    "value_b": db,
                                },
                                evidences_json=[_evidence_dict(a, "A"), _evidence_dict(b, "B")],
                            )
                        )

    # 2. Check entity-linked cross-document chunks for conflicting percentages, amounts, deadlines & dates
    chunks_by_entity: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in entity_chunks:
        etype = str(row.get("entity_type") or "").upper()
        if etype in ("SUPPLIER", "COMPANY", "CLIENT", "PROJECT", "CONTRACT", "ORGANIZATION"):
            chunks_by_entity[str(row["entity_id"])].append(row)

    for eid, rows in chunks_by_entity.items():
        # Need at least 2 distinct documents mentioning this entity
        docs_present = {str(r["document_id"]) for r in rows}
        if len(docs_present) < 2:
            continue

        entity_name = str(rows[0]["entity_name"])

        # 2a. Conflicting penalty/rate percentages in chunks mentioning same entity + penalty/clause context
        pct_rows: list[tuple[dict[str, Any], float, str]] = []
        money_rows: list[tuple[dict[str, Any], float, str]] = []
        day_rows: list[tuple[dict[str, Any], int, str]] = []
        date_rows: list[tuple[dict[str, Any], str]] = []

        for r in rows:
            txt = str(r.get("text") or "")
            txt_low = txt.lower()
            is_penalty_ctx = any(k in txt_low for k in ("penaliz", "multa", "sanci", "retraso", "demora"))
            is_expiry_ctx = any(k in txt_low for k in ("vigencia", "vencimiento", "hasta el", "vence", "plazo final", "entrega"))

            if is_penalty_ctx:
                for m in _PERCENT_RE.finditer(txt):
                    val = _parse_number(m.group(1))
                    if val is not None:
                        pct_rows.append((r, val, f"{m.group(1)}%"))
                for m in _DAYS_RE.finditer(txt):
                    day_rows.append((r, int(m.group(1)), m.group(0)))

            for m in _MONEY_RE.finditer(txt):
                cur = (m.group(1) or m.group(4) or "").upper()
                raw_v = m.group(2) or m.group(3) or ""
                val = _parse_number(raw_v)
                if val is not None and val >= 100:
                    money_rows.append((r, val, f"{cur} {raw_v}".strip()))

            if is_expiry_ctx:
                extracted_dates = _extract_dates_iso(txt)
                if extracted_dates:
                    # Take the latest date in the clause (commonly expiry/end date)
                    date_rows.append((r, sorted(extracted_dates)[-1]))

        # Compare percentages across distinct documents
        for i in range(len(pct_rows)):
            for j in range(i + 1, len(pct_rows)):
                ra, va, la = pct_rows[i]
                rb, vb, lb = pct_rows[j]
                if str(ra["document_id"]) == str(rb["document_id"]) or abs(va - vb) < 0.01:
                    continue
                dedup = ("chunk_pct", eid, *sorted([str(ra["document_id"]), str(rb["document_id"])]))
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                drafts.append(
                    DetectedFindingDraft(
                        finding_type=FindingType.INCONSISTENCY,
                        severity=FindingSeverity.HIGH,
                        title=f"Porcentaje de penalización divergente para {entity_name}",
                        summary=(
                            f"Documentos distintos asociados a «{entity_name}» especifican tasas de penalización "
                            f"diferentes: {la} en {ra['filename']} (pág. {ra['page_start']}) frente a "
                            f"{lb} en {rb['filename']} (pág. {rb['page_start']})."
                        ),
                        confidence_score=0.86,
                        analysis_json={
                            "category": "penalty_percentage",
                            "entity_id": eid,
                            "entity_name": entity_name,
                            "value_a": la,
                            "value_b": lb,
                        },
                        evidences_json=[_evidence_dict(ra, "A"), _evidence_dict(rb, "B")],
                    )
                )

        # Compare SLA / delay days across distinct documents
        for i in range(len(day_rows)):
            for j in range(i + 1, len(day_rows)):
                ra, da, la = day_rows[i]
                rb, db, lb = day_rows[j]
                if str(ra["document_id"]) == str(rb["document_id"]) or da == db:
                    continue
                dedup = ("chunk_days", eid, *sorted([str(ra["document_id"]), str(rb["document_id"])]))
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                drafts.append(
                    DetectedFindingDraft(
                        finding_type=FindingType.INCONSISTENCY,
                        severity=FindingSeverity.MEDIUM,
                        title=f"Plazo de demora/penalización inconsistente en {entity_name}",
                        summary=(
                            f"Se detectan umbrales de plazo distintos para «{entity_name}»: "
                            f"«{la}» en {ra['filename']} (pág. {ra['page_start']}) frente a "
                            f"«{lb}» en {rb['filename']} (pág. {rb['page_start']})."
                        ),
                        confidence_score=0.82,
                        analysis_json={
                            "category": "sla_days",
                            "entity_id": eid,
                            "entity_name": entity_name,
                            "value_a": la,
                            "value_b": lb,
                        },
                        evidences_json=[_evidence_dict(ra, "A"), _evidence_dict(rb, "B")],
                    )
                )

        # Compare monetary amounts across distinct documents for same entity
        for i in range(len(money_rows)):
            for j in range(i + 1, len(money_rows)):
                ra, va, la = money_rows[i]
                rb, vb, lb = money_rows[j]
                if str(ra["document_id"]) == str(rb["document_id"]):
                    continue
                if abs(va - vb) <= max(1.0, 0.01 * max(va, vb)):
                    continue
                dedup = ("chunk_money", eid, *sorted([str(ra["document_id"]), str(rb["document_id"])]))
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                drafts.append(
                    DetectedFindingDraft(
                        finding_type=FindingType.INCONSISTENCY,
                        severity=FindingSeverity.HIGH,
                        title=f"Montos económicos divergentes asociados a {entity_name}",
                        summary=(
                            f"Los documentos vinculados a «{entity_name}» reportan importes distintos: "
                            f"{la} en {ra['filename']} (pág. {ra['page_start']}) frente a "
                            f"{lb} en {rb['filename']} (pág. {rb['page_start']})."
                        ),
                        confidence_score=0.84,
                        analysis_json={
                            "category": "monetary_amount",
                            "entity_id": eid,
                            "entity_name": entity_name,
                            "value_a": la,
                            "value_b": lb,
                        },
                        evidences_json=[_evidence_dict(ra, "A"), _evidence_dict(rb, "B")],
                    )
                )

        # Compare expiry/validity dates across distinct documents for same entity
        for i in range(len(date_rows)):
            for j in range(i + 1, len(date_rows)):
                ra, da = date_rows[i]
                rb, db = date_rows[j]
                if str(ra["document_id"]) == str(rb["document_id"]) or da == db:
                    continue
                dedup = ("chunk_expiry", eid, *sorted([str(ra["document_id"]), str(rb["document_id"])]))
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                drafts.append(
                    DetectedFindingDraft(
                        finding_type=FindingType.TEMPORAL_CONFLICT,
                        severity=FindingSeverity.HIGH,
                        title=f"Fechas de vigencia/vencimiento discrepantes en {entity_name}",
                        summary=(
                            f"Los documentos de «{entity_name}» presentan fechas límite distintas: "
                            f"{da} en {ra['filename']} (pág. {ra['page_start']}) frente a "
                            f"{db} en {rb['filename']} (pág. {rb['page_start']})."
                        ),
                        confidence_score=0.85,
                        analysis_json={
                            "category": "validity_date",
                            "entity_id": eid,
                            "entity_name": entity_name,
                            "value_a": da,
                            "value_b": db,
                        },
                        evidences_json=[_evidence_dict(ra, "A"), _evidence_dict(rb, "B")],
                    )
                )

    return drafts[:40]
