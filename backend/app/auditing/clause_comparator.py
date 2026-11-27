"""Semantic + Lexical Clause Comparator highlighting textual differences and shared signals.

IMPORTANT: Comparisons are explicitly framed as analytical signals requiring human review,
never certified legal equivalence.
"""

from __future__ import annotations

import math
import re
from difflib import SequenceMatcher
from typing import Any

from rapidfuzz import fuzz

from app.schemas.auditing import ANALYTICAL_SIGNAL_DISCLAIMER, ClauseMatchItem

_SIGNAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Penalización / multa", re.compile(r"\b(?:penalizaci[óo]n(?:es)?|multa|sanci[óo]n|indemnizaci[óo]n)\b", re.I)),
    ("Obligación contractual", re.compile(r"\b(?:obligad[oa]|deber[áa]|compromete|garantiza|responsabilidad)\b", re.I)),
    ("Plazo / demora / SLA", re.compile(r"\b(?:\d+\s*d[íi]as?(?:\s*h[áa]biles|\s*naturales)?|retraso|demora|plazo|vigencia|vencimiento)\b", re.I)),
    ("Excepción / salvedad", re.compile(r"\b(?:salvo|excepto|excepci[óo]n|fuerza mayor|caso fortuito|sin perjuicio)\b", re.I)),
    ("Condición económica / monto", re.compile(r"(?:\b\d+(?:[.,]\d+)?\s*%|\b(?:USD|EUR|MXN|COP|PEN|\$|€)\s*\d)", re.I)),
    ("Confidencialidad / propiedad", re.compile(r"\b(?:confidencial|secreto|propiedad intelectual|datos personales)\b", re.I)),
    ("Terminación / rescisión", re.compile(r"\b(?:terminaci[óo]n|rescisi[óo]n|resoluci[óo]n anticipada|incumplimiento)\b", re.I)),
]

_PERCENT_RE = re.compile(r"\b(\d+(?:[.,]\d+)?)\s*%")
_DAYS_RE = re.compile(r"\b(\d+)\s*(d[íi]as?(?:\s*h[áa]biles|\s*naturales)?|meses|a[ñn]os)\b", re.I)
_MONEY_RE = re.compile(
    r"(?:(USD|EUR|MXN|COP|PEN|\$|€)\s*(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)|"
    r"(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(USD|EUR|MXN|COP|PEN|d[óo]lares|euros))",
    re.I,
)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]20\d{2})\b")


def cosine_similarity(vec_a: list[float] | None, vec_b: list[float] | None) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=False))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def extract_clause_signals(text: str) -> set[str]:
    found: set[str] = set()
    for label, pattern in _SIGNAL_PATTERNS:
        if pattern.search(text):
            found.add(label)
    return found


def extract_quantitative_tokens(text: str) -> dict[str, set[str]]:
    percents = {m.group(1).replace(",", ".") + "%" for m in _PERCENT_RE.finditer(text)}
    durations = {f"{m.group(1)} {m.group(2).lower()}" for m in _DAYS_RE.finditer(text)}
    money: set[str] = set()
    for m in _MONEY_RE.finditer(text):
        cur = (m.group(1) or m.group(4) or "").upper()
        val = (m.group(2) or m.group(3) or "").strip()
        if val:
            money.add(f"{cur} {val}".strip())
    dates = {m.group(1) for m in _ISO_DATE_RE.finditer(text)}
    return {"percents": percents, "durations": durations, "money": money, "dates": dates}


def compute_textual_differences(text_a: str, text_b: str) -> list[str]:
    """Produces transparent, deterministic differences between two clauses (numbers, dates, wording)."""
    diffs: list[str] = []
    qa = extract_quantitative_tokens(text_a)
    qb = extract_quantitative_tokens(text_b)

    if qa["percents"] != qb["percents"] and (qa["percents"] or qb["percents"]):
        diffs.append(
            f"Porcentajes distintos — Doc A: {', '.join(sorted(qa['percents'])) or 'ninguno'} | "
            f"Doc B: {', '.join(sorted(qb['percents'])) or 'ninguno'}"
        )
    if qa["durations"] != qb["durations"] and (qa["durations"] or qb["durations"]):
        diffs.append(
            f"Plazos distintos — Doc A: {', '.join(sorted(qa['durations'])) or 'ninguno'} | "
            f"Doc B: {', '.join(sorted(qb['durations'])) or 'ninguno'}"
        )
    if qa["money"] != qb["money"] and (qa["money"] or qb["money"]):
        diffs.append(
            f"Montos distintos — Doc A: {', '.join(sorted(qa['money'])) or 'ninguno'} | "
            f"Doc B: {', '.join(sorted(qb['money'])) or 'ninguno'}"
        )
    if qa["dates"] != qb["dates"] and (qa["dates"] or qb["dates"]):
        diffs.append(
            f"Fechas distintas — Doc A: {', '.join(sorted(qa['dates'])) or 'ninguno'} | "
            f"Doc B: {', '.join(sorted(qb['dates'])) or 'ninguno'}"
        )

    # Highlight up to 2 concrete word-level replacement spans via SequenceMatcher
    words_a = text_a.split()
    words_b = text_b.split()
    matcher = SequenceMatcher(None, [w.lower() for w in words_a], [w.lower() for w in words_b])
    word_diffs = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace" and word_diffs < 2:
            seg_a = " ".join(words_a[i1:i2])[:90]
            seg_b = " ".join(words_b[j1:j2])[:90]
            if seg_a.lower() != seg_b.lower() and (len(seg_a) >= 4 or len(seg_b) >= 4):
                diffs.append(f"Redacción divergente: «{seg_a}» vs. «{seg_b}»")
                word_diffs += 1

    if not diffs:
        diffs.append("Sin divergencias cuantitativas o de redacción sustancial detectadas.")
    return diffs[:6]


def compare_document_chunks(
    *,
    chunks_a: list[dict[str, Any]],
    chunks_b: list[dict[str, Any]],
    min_similarity: float = 0.45,
    max_matches: int = 15,
) -> list[ClauseMatchItem]:
    """Pairs structurally and semantically comparable clauses across two documents."""
    matches: list[ClauseMatchItem] = []

    for ca in chunks_a:
        text_a = str(ca.get("text") or "").strip()
        if len(text_a) < 25:
            continue
        emb_a = ca.get("embedding")
        sig_a = extract_clause_signals(text_a)
        best_for_a: ClauseMatchItem | None = None

        for cb in chunks_b:
            text_b = str(cb.get("text") or "").strip()
            if len(text_b) < 25:
                continue
            emb_b = cb.get("embedding")

            sem = cosine_similarity(emb_a, emb_b)
            lex = fuzz.token_set_ratio(text_a[:1200], text_b[:1200]) / 100.0
            # Blend semantic + lexical; if embeddings unavailable, lean on lexical
            if emb_a and emb_b:
                combined = 0.65 * max(0.0, sem) + 0.35 * lex
            else:
                combined = lex

            sig_b = extract_clause_signals(text_b)
            shared_sigs = sorted(sig_a & sig_b)
            # Slight analytical bonus when both share explicit legal/audit category markers
            if shared_sigs:
                combined = min(1.0, combined + 0.04 * min(len(shared_sigs), 3))

            if combined < min_similarity:
                continue

            if best_for_a is None or combined > best_for_a.combined_score:
                diffs = compute_textual_differences(text_a, text_b)
                note = (
                    f"Señal analítica de similitud ({round(combined * 100)}%): "
                    f"coincidencia semántica {round(max(0.0, sem) * 100)}% y léxica {round(lex * 100)}%. "
                    f"{ANALYTICAL_SIGNAL_DISCLAIMER}"
                )
                best_for_a = ClauseMatchItem(
                    chunk_a_id=str(ca["chunk_id"]),
                    clause_a_title=str(ca.get("section_title") or f"Fragmento #{int(ca.get('chunk_index', 0)) + 1}"),
                    clause_a_page=int(ca.get("page_start") or 1),
                    clause_a_excerpt=text_a[:480],
                    chunk_b_id=str(cb["chunk_id"]),
                    clause_b_title=str(cb.get("section_title") or f"Fragmento #{int(cb.get('chunk_index', 0)) + 1}"),
                    clause_b_page=int(cb.get("page_start") or 1),
                    clause_b_excerpt=text_b[:480],
                    semantic_similarity=round(max(0.0, sem), 4),
                    lexical_similarity=round(lex, 4),
                    combined_score=round(combined, 4),
                    shared_signals=shared_sigs,
                    textual_differences=diffs,
                    analytical_note=note,
                )

        if best_for_a is not None:
            matches.append(best_for_a)

    matches.sort(key=lambda m: m.combined_score, reverse=True)
    return matches[:max_matches]
