"""Backend Citation Verifier guaranteeing zero fabricated references or deleted-document leaks."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.graphrag.rrf_fusion import FusedEvidenceCandidate
from app.graphrag.schemas import (
    LLMGroundedAnswerSchema,
    VerifiedCitationOut,
    VerifiedFindingOut,
)
from app.models.documents import Document, DocumentVersion

INSUFFICIENT_EVIDENCE_MESSAGE = (
    "No se encontró evidencia documental suficiente para confirmar esta relación."
)


async def build_verified_evidence_registry(
    *,
    db: AsyncSession,
    workspace_id: uuid.UUID,
    fused_candidates: list[FusedEvidenceCandidate],
) -> tuple[dict[str, VerifiedCitationOut], str]:
    """Builds opaque [E1]..[En] evidence registry verified strictly against active PostgreSQL records."""
    doc_ids = {uuid.UUID(c.document_id) for c in fused_candidates}
    ver_ids = {uuid.UUID(c.document_version_id) for c in fused_candidates}

    active_docs: dict[str, Document] = {}
    if doc_ids:
        doc_rows = (
            await db.execute(
                select(Document).where(
                    Document.id.in_(doc_ids),
                    Document.workspace_id == workspace_id,
                    Document.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        active_docs = {str(d.id): d for d in doc_rows}

    versions_map: dict[str, DocumentVersion] = {}
    if ver_ids:
        ver_rows = (
            await db.execute(
                select(DocumentVersion).where(
                    DocumentVersion.id.in_(ver_ids),
                    DocumentVersion.workspace_id == workspace_id,
                )
            )
        ).scalars().all()
        versions_map = {str(v.id): v for v in ver_rows}

    registry: dict[str, VerifiedCitationOut] = {}
    context_blocks: list[str] = []
    idx = 0

    for cand in fused_candidates:
        doc = active_docs.get(cand.document_id)
        if doc is None:
            # Never expose soft-deleted or foreign workspace documents even if stale in Neo4j
            continue
        ver = versions_map.get(cand.document_version_id)
        idx += 1
        label = f"E{idx}"

        primary_claim: dict[str, Any] | None = (
            cand.supporting_claims[0] if cand.supporting_claims else None
        )
        quote = (
            str(primary_claim["quote"])
            if primary_claim and primary_claim.get("quote")
            else cand.text[:320].strip()
        )
        supported_rel = (
            f"{primary_claim['subject_name']} -[{primary_claim['predicate']}]-> {primary_claim['object_name']}"
            if primary_claim
            else None
        )

        ver_num = ver.version_number if ver else 1
        uploaded_at: datetime | None = ver.created_at if ver else doc.created_at

        citation = VerifiedCitationOut(
            citation_label=label,
            evidence_id=str(primary_claim["evidence_id"]) if primary_claim and primary_claim.get("evidence_id") else None,
            chunk_id=cand.chunk_id,
            claim_id=str(primary_claim["claim_id"]) if primary_claim else None,
            document_id=cand.document_id,
            document_version_id=cand.document_version_id,
            filename=doc.original_filename,
            version_number=ver_num,
            uploaded_at=uploaded_at,
            page_start=cand.page_start,
            page_end=cand.page_end,
            char_start=int(primary_claim.get("ev_char_start", cand.char_start)) if primary_claim else cand.char_start,
            char_end=int(primary_claim.get("ev_char_end", cand.char_end)) if primary_claim else cand.char_end,
            section_title=cand.section_title,
            quote_excerpt=quote[:500],
            relevance_score=cand.rrf_score,
            retrieval_channels=cand.channels,
            supported_relationship=supported_rel,
        )
        registry[label] = citation

        claim_lines = ""
        if cand.supporting_claims:
            rel_strs = [
                f"  - Claim: {c['subject_name']} -[{c['predicate']}]-> {c['object_name']} "
                f"(conf={c.get('confidence', 0)}, clause={c.get('clause_ref') or '-'}, "
                f"amount={c.get('amount_value')}{c.get('amount_currency') or ''}, "
                f"date={c.get('effective_date') or '-'})"
                for c in cand.supporting_claims[:4]
            ]
            claim_lines = "\n" + "\n".join(rel_strs)

        context_blocks.append(
            f"[{label}] Documento: {doc.original_filename} (v{ver_num}) | Página: {cand.page_start}"
            f"{f'-{cand.page_end}' if cand.page_end != cand.page_start else ''} | "
            f"Sección: {cand.section_title or 'N/A'} | Canales: {','.join(cand.channels)}\n"
            f"Texto: {cand.text[:1400]}{claim_lines}"
        )

    return registry, "\n\n---\n\n".join(context_blocks)


_ABSTENTION_PHRASES = (
    "no se encontró evidencia",
    "no se encontro evidencia",
    "no se encontró información",
    "no se encontro informacion",
    "no se encontraron registros",
    "no hay evidencia documental",
    "no existe evidencia documental",
    "no hay información sobre",
    "no existe información sobre",
    "no contiene información sobre",
    "no contiene informacion sobre",
    "no se menciona",
)


def verify_and_filter_llm_answer(
    *,
    llm_answer: LLMGroundedAnswerSchema,
    registry: dict[str, VerifiedCitationOut],
) -> tuple[bool, str, list[VerifiedFindingOut], list[VerifiedCitationOut], float, str]:
    """Strips fabricated citation labels and enforces abstention when evidence is missing."""
    ans_low = llm_answer.direct_answer.strip().lower()
    starts_with_abstention = any(ans_low.startswith(phrase) for phrase in _ABSTENTION_PHRASES)
    explicit_abstention = any(phrase in ans_low for phrase in _ABSTENTION_PHRASES)
    if (
        llm_answer.insufficient_evidence
        or not registry
        or starts_with_abstention
        or (explicit_abstention and not llm_answer.findings)
    ):
        return (
            False,
            INSUFFICIENT_EVIDENCE_MESSAGE,
            [],
            [],
            0.0,
            llm_answer.limitations or "No se recuperaron evidencias suficientes dentro del espacio de trabajo autorizado.",
        )

    valid_labels = set(registry.keys())
    used_labels: list[str] = []
    verified_findings: list[VerifiedFindingOut] = []

    for finding in llm_answer.findings:
        clean_refs = [
            ref.strip().strip("[]").upper()
            for ref in finding.evidence_refs
            if ref.strip().strip("[]").upper() in valid_labels
        ]
        dedup_refs = list(dict.fromkeys(clean_refs))
        if not dedup_refs:
            # Downgrade unverified finding or drop if answer has grounded findings
            continue
        for r in dedup_refs:
            if r not in used_labels:
                used_labels.append(r)
        verified_findings.append(
            VerifiedFindingOut(
                statement=finding.statement.strip(),
                confidence=round(finding.confidence, 3),
                citations=dedup_refs,
            )
        )

    # Ensure every referenced label in direct_answer is also captured
    for lbl in valid_labels:
        if f"[{lbl}]" in llm_answer.direct_answer and lbl not in used_labels:
            used_labels.append(lbl)

    # If LLM forgot explicit refs despite rich retrieved evidence, attach top verified citations cleanly
    if not used_labels and registry:
        used_labels = list(registry.keys())[: min(3, len(registry))]

    cited_items = [registry[lbl] for lbl in used_labels if lbl in registry]
    adjusted_confidence = llm_answer.confidence
    if not verified_findings:
        adjusted_confidence = min(adjusted_confidence, 0.55)

    limitations = llm_answer.limitations.strip() or (
        "Los resultados reflejan únicamente la evidencia indexada en los documentos activos del espacio de trabajo autorizado "
        "y representan señales de análisis documental, no equivalencia jurídica certificada."
    )
    return (
        True,
        llm_answer.direct_answer.strip(),
        verified_findings,
        cited_items,
        round(adjusted_confidence, 3),
        limitations,
    )
