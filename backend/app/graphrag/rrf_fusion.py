"""Weighted Reciprocal Rank Fusion (RRF) and anti-hallucination evidence grounding threshold."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FusedEvidenceCandidate:
    chunk_id: str
    document_id: str
    document_version_id: str
    project_id: str
    filename: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    section_title: str
    text: str
    rrf_score: float = 0.0
    vector_score: float = 0.0
    fulltext_score: float = 0.0
    graph_claim_boost: float = 0.0
    channels: list[str] = field(default_factory=list)
    supporting_claims: list[dict[str, Any]] = field(default_factory=list)


def reciprocal_rank_fusion(
    *,
    vector_hits: list[dict[str, Any]],
    fulltext_hits: list[dict[str, Any]],
    graph_claims: list[dict[str, Any]],
    k: int = 60,
    w_vector: float = 1.0,
    w_fulltext: float = 0.9,
    w_graph: float = 1.25,
    max_candidates: int = 12,
) -> list[FusedEvidenceCandidate]:
    """Combines vector, Lucene full-text, and graph-backed claim chunks strictly via RRF ranks.

    Raw cosine scores and Lucene BM25 scores are NEVER added directly.
    """
    candidates: dict[str, FusedEvidenceCandidate] = {}

    def _get_or_init(row: dict[str, Any], text_key: str = "text") -> FusedEvidenceCandidate:
        cid = str(row["chunk_id"])
        if cid not in candidates:
            candidates[cid] = FusedEvidenceCandidate(
                chunk_id=cid,
                document_id=str(row["document_id"]),
                document_version_id=str(row["document_version_id"]),
                project_id=str(row["project_id"]),
                filename=str(row["filename"]),
                page_start=int(row["page_start"] or 1),
                page_end=int(row["page_end"] or row["page_start"] or 1),
                char_start=int(row["char_start"] or 0),
                char_end=int(row["char_end"] or 0),
                section_title=str(row.get("section_title") or ""),
                text=str(row.get(text_key) or ""),
            )
        return candidates[cid]

    for rank, row in enumerate(vector_hits, start=1):
        cand = _get_or_init(row, "text")
        cand.vector_score = max(cand.vector_score, float(row.get("vector_score") or 0.0))
        cand.rrf_score += w_vector / (k + rank)
        if "vector" not in cand.channels:
            cand.channels.append("vector")

    for rank, row in enumerate(fulltext_hits, start=1):
        cand = _get_or_init(row, "text")
        cand.fulltext_score = max(cand.fulltext_score, float(row.get("fulltext_score") or 0.0))
        cand.rrf_score += w_fulltext / (k + rank)
        if "fulltext" not in cand.channels:
            cand.channels.append("fulltext")

    # Rank graph-backed chunks by max claim confidence + number of claims supported
    seen_graph_chunks: list[str] = []
    for cl in graph_claims:
        cand = _get_or_init(cl, "chunk_text")
        cand.supporting_claims.append(cl)
        cid = cand.chunk_id
        if cid not in seen_graph_chunks:
            seen_graph_chunks.append(cid)

    for rank, cid in enumerate(seen_graph_chunks, start=1):
        cand = candidates[cid]
        cand.graph_claim_boost = round(w_graph / (k + rank), 5)
        cand.rrf_score += cand.graph_claim_boost
        if "graph" not in cand.channels:
            cand.channels.append("graph")

    # Slight corroboration tie-breaker for chunks confirmed by 2+ independent retrieval channels
    for cand in candidates.values():
        if len(cand.channels) >= 2:
            cand.rrf_score *= 1.0 + 0.08 * (len(cand.channels) - 1)
        cand.rrf_score = round(cand.rrf_score, 6)

    ranked = sorted(candidates.values(), key=lambda c: c.rrf_score, reverse=True)
    return ranked[:max_candidates]


def has_sufficient_grounding_evidence(
    *,
    fused: list[FusedEvidenceCandidate],
    matched_entities_count: int,
    min_vector_score: float = 0.42,
    min_fulltext_score: float = 0.55,
) -> bool:
    """Determines deterministically whether retrieved evidence justifies grounded answer generation.

    Expects true cosine similarity in [-1.0, 1.0] (converted from Neo4j's (1+cos)/2 scale).
    Unrelated same-language queries score ~0.15-0.25 with bge-m3; relevant chunks score >= 0.42.
    """
    if not fused:
        return False

    best_vec = max((c.vector_score for c in fused), default=0.0)
    best_ft = max((c.fulltext_score for c in fused), default=0.0)
    has_graph_claims = any(bool(c.supporting_claims) for c in fused)

    if matched_entities_count > 0 and (has_graph_claims or best_ft >= 0.35 or best_vec >= 0.32):
        return True
    if best_ft >= min_fulltext_score and (best_vec >= 0.30 or best_ft >= 1.2):
        return True
    if best_vec >= min_vector_score:
        return True
    return False
