"""Unit tests for Lucene query sanitization, RRF fusion, grounding thresholds, and Citation Verifier."""

from __future__ import annotations

from app.graph.cypher_catalog import build_safe_lucene_query
from app.graphrag.citation_verifier import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    verify_and_filter_llm_answer,
)
from app.graphrag.query_understanding import heuristic_query_understanding
from app.graphrag.rrf_fusion import (
    has_sufficient_grounding_evidence,
    reciprocal_rank_fusion,
)
from app.graphrag.schemas import (
    LLMGroundedAnswerSchema,
    LLMGroundedFinding,
    QueryIntent,
    VerifiedCitationOut,
)


def test_lucene_query_sanitizer_neutralizes_injection_operators() -> None:
    malicious = 'Proyecto X && (penalizacion:5%* OR [A TO Z]) "injection" ~2 ^9!'
    safe = build_safe_lucene_query(malicious)
    for forbidden in ("&&", "||", ":", "*", "?", "~", "^", '"', "(", ")", "[", "]"):
        assert forbidden not in safe
    assert "Proyecto" in safe
    assert "penalizacion" in safe


def test_rrf_fusion_corroborates_multi_channel_chunks_without_adding_raw_scores() -> None:
    def _chunk(cid: str, doc: str, score_key: str, score: float) -> dict:
        return {
            "chunk_id": cid,
            "document_id": doc,
            "document_version_id": f"{doc}-v1",
            "project_id": "p1",
            "filename": f"{doc}.pdf",
            "page_start": 2,
            "page_end": 2,
            "char_start": 0,
            "char_end": 120,
            "section_title": "CLÁUSULA 8",
            "text": f"Texto de {cid}",
            score_key: score,
        }

    vec = [_chunk("c1", "d1", "vector_score", 0.82), _chunk("c2", "d2", "vector_score", 0.78)]
    ft = [_chunk("c2", "d2", "fulltext_score", 14.5), _chunk("c3", "d3", "fulltext_score", 9.1)]
    graph = [
        {
            "claim_id": "cl1",
            "subject_name": "Proveedor Alfa",
            "predicate": "PROVEEDOR_DE",
            "object_name": "Proyecto X",
            "confidence": 0.94,
            "evidence_id": "ev1",
            "quote": "Proveedor Alfa actua como proveedor de Proyecto X",
            "chunk_id": "c2",
            "document_id": "d2",
            "document_version_id": "d2-v1",
            "project_id": "p1",
            "filename": "d2.pdf",
            "page_start": 2,
            "page_end": 2,
            "char_start": 0,
            "char_end": 120,
            "section_title": "CLÁUSULA 8",
            "chunk_text": "Texto de c2",
        }
    ]

    fused = reciprocal_rank_fusion(vector_hits=vec, fulltext_hits=ft, graph_claims=graph)
    # c2 appears in ALL THREE channels (vector + fulltext + graph) so it MUST rank #1!
    assert fused[0].chunk_id == "c2"
    assert set(fused[0].channels) == {"vector", "fulltext", "graph"}
    assert has_sufficient_grounding_evidence(fused=fused, matched_entities_count=1) is True

    # Low relevance single channel without entities must fail grounding threshold
    weak = reciprocal_rank_fusion(
        vector_hits=[_chunk("cw", "dw", "vector_score", 0.21)],
        fulltext_hits=[],
        graph_claims=[],
    )
    assert has_sufficient_grounding_evidence(fused=weak, matched_entities_count=0) is False


def test_citation_verifier_strips_fabricated_refs_and_enforces_abstention() -> None:
    registry = {
        "E1": VerifiedCitationOut(
            citation_label="E1",
            chunk_id="c1",
            document_id="d1",
            document_version_id="v1",
            filename="Contrato_001.pdf",
            page_start=12,
            page_end=12,
            char_start=10,
            char_end=80,
            quote_excerpt="Penalizacion del 5%",
        )
    }

    # Case 1: LLM fabricates [E99] alongside valid [E1]
    llm_ans = LLMGroundedAnswerSchema(
        insufficient_evidence=False,
        direct_answer="El contrato incluye una penalización del 5% [E1].",
        findings=[
            LLMGroundedFinding(statement="Hallazgo real", evidence_refs=["E1", "E99"], confidence=0.9),
            LLMGroundedFinding(statement="Hallazgo inventado", evidence_refs=["E42"], confidence=0.95),
        ],
        confidence=0.88,
    )
    ok, _, findings, cits, _, _ = verify_and_filter_llm_answer(
        llm_answer=llm_ans, registry=registry
    )
    assert ok is True
    assert len(findings) == 1
    assert findings[0].citations == ["E1"]
    assert [c.citation_label for c in cits] == ["E1"]

    # Case 2: LLM signals insufficient evidence
    abst = LLMGroundedAnswerSchema(
        insufficient_evidence=True,
        direct_answer="Sin evidencia.",
        findings=[],
        confidence=0.0,
    )
    ok2, ans2, f2, c2, conf2, _ = verify_and_filter_llm_answer(
        llm_answer=abst, registry=registry
    )
    assert ok2 is False
    assert ans2 == INSUFFICIENT_EVIDENCE_MESSAGE
    assert f2 == []
    assert c2 == []
    assert conf2 == 0.0


def test_heuristic_query_understanding_intents() -> None:
    q1 = heuristic_query_understanding(
        "¿Qué proveedores comparten cláusulas de penalización similares con el Proyecto X?"
    )
    assert q1.intent == QueryIntent.CLAUSE_COMPARISON
    assert any("Proyecto X" in e for e in q1.mentioned_entities)

    q2 = heuristic_query_understanding("¿Existen fechas contradictorias entre Contrato 001 y Anexo 002?")
    assert q2.intent == QueryIntent.INCONSISTENCY_CHECK
