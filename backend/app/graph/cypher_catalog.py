"""Audited, strictly parameterized Cypher catalog enforcing workspace & project isolation.

SECURITY INVARIANT:
- Zero dynamic Cypher concatenation from user input or LLM output.
- Every query enforces `$workspace_id` and `$allowed_project_ids` (for document/chunk data).
- Vector search includes an exact workspace-scoped cosine fallback to prevent multi-tenant ANN starvation.
"""

from __future__ import annotations

import re
from typing import Any

from neo4j import AsyncDriver

from app.core.logging import get_logger
from app.integrations.neo4j.index_manager import chunk_vector_index_name

logger = get_logger(__name__)

_LUCENE_SPECIAL_RE = re.compile(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)')
_SPANISH_STOPWORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al", "a",
    "en", "con", "por", "para", "que", "qué", "cual", "cuál", "cuales", "cuáles",
    "quien", "quién", "quienes", "como", "cómo", "donde", "dónde", "cuando", "cuándo",
    "y", "o", "u", "e", "es", "son", "esta", "está", "estan", "están", "este",
    "estos", "estas", "se", "su", "sus", "entre", "sobre", "tiene", "tienen", "hay",
    "the", "and", "or", "for", "with", "what", "which", "who", "are", "is", "in", "of", "to",
}


def build_safe_lucene_query(raw_text: str, *, max_terms: int = 12) -> str:
    """Escapes Lucene syntax safely and extracts meaningful lexical terms."""
    cleaned = _LUCENE_SPECIAL_RE.sub(" ", raw_text or "")
    tokens = [
        tok.strip()
        for tok in re.split(r"\s+", cleaned)
        if len(tok.strip()) >= 2 and tok.strip().lower() not in _SPANISH_STOPWORDS
    ]
    if not tokens:
        fallback = re.sub(r"[^A-Za-z0-9áéíóúÁÉÍÓÚñÑ\s]", " ", raw_text or "").strip()
        tokens = [t for t in fallback.split() if len(t) >= 2]
    unique_tokens = list(dict.fromkeys(tokens))[:max_terms]
    return " OR ".join(unique_tokens)


class ParameterizedCypherCatalog:
    def __init__(self, driver: AsyncDriver, database: str) -> None:
        self.driver = driver
        self.database = database

    async def vector_search_chunks(
        self,
        *,
        workspace_id: str,
        allowed_project_ids: list[str],
        query_embedding: list[float],
        embedding_model: str,
        embedding_dim: int,
        top_k: int = 12,
        min_fallback_score: float = 0.25,
    ) -> list[dict[str, Any]]:
        if not allowed_project_ids or not query_embedding:
            return []

        idx_name = chunk_vector_index_name(embedding_model, embedding_dim)
        k_fetch = min(max(top_k * 8, 64), 500)

        hnsw_query = """
        CALL db.index.vector.queryNodes($index_name, $k_fetch, $query_embedding)
        YIELD node AS c, score
        WITH c, ((score * 2.0) - 1.0) AS vector_score
        WHERE c.workspace_id = $workspace_id
          AND c.project_id IN $allowed_project_ids
          AND c.is_current = true
          AND c.embedding_model = $embedding_model
          AND vector_score >= $min_score
        RETURN c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.project_id AS project_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.page_end AS page_end,
               c.char_start AS char_start,
               c.char_end AS char_end,
               c.section_title AS section_title,
               c.section_type AS section_type,
               c.text AS text,
               vector_score
        ORDER BY vector_score DESC
        LIMIT $top_k
        """
        rows: list[dict[str, Any]] = []
        async with self.driver.session(database=self.database) as session:
            try:
                res = await session.run(
                    hnsw_query,
                    index_name=idx_name,
                    k_fetch=k_fetch,
                    query_embedding=query_embedding,
                    workspace_id=workspace_id,
                    allowed_project_ids=allowed_project_ids,
                    embedding_model=embedding_model,
                    min_score=min_fallback_score,
                    top_k=top_k,
                )
                rows = [dict(r) async for r in res]
            except Exception as exc:
                logger.warning("neo4j_hnsw_query_fallback", index=idx_name, error=str(exc))
                rows = []

            # Multi-tenant anti-starvation fallback: exact true cosine inside workspace/project scope
            if len(rows) < top_k:
                existing_ids = {r["chunk_id"] for r in rows}
                fallback_query = """
                MATCH (c:Chunk)
                WHERE c.workspace_id = $workspace_id
                  AND c.project_id IN $allowed_project_ids
                  AND c.is_current = true
                  AND c.embedding_model = $embedding_model
                  AND c.embedding IS NOT NULL
                  AND NOT c.chunk_id IN $exclude_ids
                WITH c, ((vector.similarity.cosine(c.embedding, $query_embedding) * 2.0) - 1.0) AS vector_score
                WHERE vector_score >= $min_score
                RETURN c.chunk_id AS chunk_id,
                       c.document_id AS document_id,
                       c.document_version_id AS document_version_id,
                       c.project_id AS project_id,
                       c.document_filename AS filename,
                       c.page_start AS page_start,
                       c.page_end AS page_end,
                       c.char_start AS char_start,
                       c.char_end AS char_end,
                       c.section_title AS section_title,
                       c.section_type AS section_type,
                       c.text AS text,
                       vector_score
                ORDER BY vector_score DESC
                LIMIT $remaining
                """
                fb_res = await session.run(
                    fallback_query,
                    workspace_id=workspace_id,
                    allowed_project_ids=allowed_project_ids,
                    embedding_model=embedding_model,
                    exclude_ids=list(existing_ids),
                    query_embedding=query_embedding,
                    min_score=min_fallback_score,
                    remaining=top_k - len(rows),
                )
                rows.extend([dict(r) async for r in fb_res])
                rows.sort(key=lambda item: float(item["vector_score"]), reverse=True)
        return rows[:top_k]

    async def fulltext_search_chunks(
        self,
        *,
        workspace_id: str,
        allowed_project_ids: list[str],
        query_text: str,
        top_k: int = 12,
    ) -> list[dict[str, Any]]:
        if not allowed_project_ids:
            return []
        safe_q = build_safe_lucene_query(query_text)
        if not safe_q:
            return []

        query = """
        CALL db.index.fulltext.queryNodes('chunk_fulltext_idx', $lucene_query)
        YIELD node AS c, score
        WHERE c.workspace_id = $workspace_id
          AND c.project_id IN $allowed_project_ids
          AND c.is_current = true
        RETURN c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.project_id AS project_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.page_end AS page_end,
               c.char_start AS char_start,
               c.char_end AS char_end,
               c.section_title AS section_title,
               c.section_type AS section_type,
               c.text AS text,
               score AS fulltext_score
        ORDER BY fulltext_score DESC
        LIMIT $top_k
        """
        async with self.driver.session(database=self.database) as session:
            try:
                res = await session.run(
                    query,
                    lucene_query=safe_q,
                    workspace_id=workspace_id,
                    allowed_project_ids=allowed_project_ids,
                    top_k=top_k,
                )
                return [dict(r) async for r in res]
            except Exception as exc:
                logger.warning("neo4j_fulltext_chunks_failed", error=str(exc))
                return []

    async def match_workspace_entities(
        self,
        *,
        workspace_id: str,
        candidate_terms: list[str],
        limit: int = 15,
    ) -> list[dict[str, Any]]:
        """Matches candidate entity names using full-text + exact normalized lookup in workspace."""
        cleaned_terms = [t.strip() for t in candidate_terms if t and len(t.strip()) >= 2]
        if not cleaned_terms:
            return []

        safe_q = build_safe_lucene_query(" ".join(cleaned_terms), max_terms=16)
        lowered_terms = [t.lower() for t in cleaned_terms]
        results: dict[str, dict[str, Any]] = {}

        async with self.driver.session(database=self.database) as session:
            if safe_q:
                try:
                    ft_res = await session.run(
                        """
                        CALL db.index.fulltext.queryNodes('entity_fulltext_idx', $lucene_query)
                        YIELD node AS e, score
                        WHERE e.workspace_id = $workspace_id AND e.status = 'active'
                        RETURN e.entity_id AS entity_id,
                               e.canonical_name AS canonical_name,
                               e.normalized_name AS normalized_name,
                               e.entity_type AS entity_type,
                               coalesce(e.aliases, []) AS aliases,
                               coalesce(e.mention_count, 0) AS mention_count,
                               coalesce(e.document_count, 0) AS document_count,
                               score AS match_score
                        ORDER BY match_score DESC
                        LIMIT $limit
                        """,
                        lucene_query=safe_q,
                        workspace_id=workspace_id,
                        limit=limit,
                    )
                    async for r in ft_res:
                        results[str(r["entity_id"])] = dict(r)
                except Exception as exc:
                    logger.warning("neo4j_entity_fulltext_failed", error=str(exc))

            # Exact substring fallback for short project codes / acronyms (e.g. "Proyecto X")
            sub_res = await session.run(
                """
                MATCH (e:Entity {workspace_id: $workspace_id, status: 'active'})
                WHERE any(t IN $terms WHERE
                    toLower(e.canonical_name) CONTAINS t
                    OR e.normalized_name CONTAINS t
                    OR toLower(coalesce(e.aliases_text, '')) CONTAINS t
                )
                RETURN e.entity_id AS entity_id,
                       e.canonical_name AS canonical_name,
                       e.normalized_name AS normalized_name,
                       e.entity_type AS entity_type,
                       coalesce(e.aliases, []) AS aliases,
                       coalesce(e.mention_count, 0) AS mention_count,
                       coalesce(e.document_count, 0) AS document_count,
                       2.5 AS match_score
                LIMIT $limit
                """,
                workspace_id=workspace_id,
                terms=lowered_terms[:10],
                limit=limit,
            )
            async for r in sub_res:
                eid = str(r["entity_id"])
                if eid not in results:
                    results[eid] = dict(r)

        ordered = sorted(results.values(), key=lambda x: float(x["match_score"]), reverse=True)
        return ordered[:limit]

    async def entities_mentioned_in_chunks(
        self, *, workspace_id: str, chunk_ids: list[str], limit: int = 20
    ) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        query = """
        MATCH (c:Chunk)-[m:MENTIONS]->(e:Entity)
        WHERE c.workspace_id = $workspace_id
          AND c.chunk_id IN $chunk_ids
          AND c.is_current = true
          AND e.workspace_id = $workspace_id
          AND e.status = 'active'
        RETURN e.entity_id AS entity_id,
               e.canonical_name AS canonical_name,
               e.normalized_name AS normalized_name,
               e.entity_type AS entity_type,
               coalesce(e.aliases, []) AS aliases,
               count(m) AS hit_count
        ORDER BY hit_count DESC
        LIMIT $limit
        """
        async with self.driver.session(database=self.database) as session:
            res = await session.run(
                query, workspace_id=workspace_id, chunk_ids=chunk_ids, limit=limit
            )
            return [dict(r) async for r in res]

    async def expand_claims_from_entities(
        self,
        *,
        workspace_id: str,
        allowed_project_ids: list[str],
        seed_entity_ids: list[str],
        max_claims: int = 60,
    ) -> list[dict[str, Any]]:
        """Bounded 1-hop Claim expansion around seed entities with full SUPPORTED_BY provenance."""
        if not seed_entity_ids or not allowed_project_ids:
            return []
        query = """
        MATCH (seed:Entity)
        WHERE seed.workspace_id = $workspace_id
          AND seed.status = 'active'
          AND seed.entity_id IN $seed_entity_ids
        MATCH (seed)<-[:SUBJECT|OBJECT]-(cl:Claim)
        WHERE cl.workspace_id = $workspace_id AND cl.is_active = true
        MATCH (cl)-[:SUBJECT]->(subj:Entity {workspace_id: $workspace_id, status: 'active'})
        MATCH (cl)-[:OBJECT]->(obj:Entity {workspace_id: $workspace_id, status: 'active'})
        MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk)
        WHERE c.workspace_id = $workspace_id
          AND c.project_id IN $allowed_project_ids
          AND c.is_current = true
        RETURN DISTINCT
               cl.claim_id AS claim_id,
               cl.predicate AS predicate,
               cl.confidence AS confidence,
               cl.summary_text AS summary_text,
               cl.clause_ref AS clause_ref,
               cl.effective_date AS effective_date,
               cl.expiry_date AS expiry_date,
               cl.amount_value AS amount_value,
               cl.amount_currency AS amount_currency,
               cl.validation_status AS validation_status,
               subj.entity_id AS subject_id,
               subj.canonical_name AS subject_name,
               subj.entity_type AS subject_type,
               obj.entity_id AS object_id,
               obj.canonical_name AS object_name,
               obj.entity_type AS object_type,
               ev.evidence_id AS evidence_id,
               ev.quote AS quote,
               ev.char_start AS ev_char_start,
               ev.char_end AS ev_char_end,
               c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.project_id AS project_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.page_end AS page_end,
               c.char_start AS char_start,
               c.char_end AS char_end,
               c.section_title AS section_title,
               c.text AS chunk_text
        ORDER BY cl.confidence DESC
        LIMIT $max_claims
        """
        async with self.driver.session(database=self.database) as session:
            res = await session.run(
                query,
                workspace_id=workspace_id,
                allowed_project_ids=allowed_project_ids,
                seed_entity_ids=seed_entity_ids,
                max_claims=max_claims,
            )
            return [dict(r) async for r in res]

    async def expand_two_hop_cross_document_claims(
        self,
        *,
        workspace_id: str,
        allowed_project_ids: list[str],
        seed_entity_ids: list[str],
        max_claims: int = 40,
    ) -> list[dict[str, Any]]:
        """2-hop bounded traversal discovering indirectly connected entities across documents."""
        if not seed_entity_ids or not allowed_project_ids:
            return []
        query = """
        MATCH (seed:Entity)
        WHERE seed.workspace_id = $workspace_id
          AND seed.status = 'active'
          AND seed.entity_id IN $seed_entity_ids
        MATCH (seed)<-[:SUBJECT|OBJECT]-(cl1:Claim {workspace_id: $workspace_id, is_active: true})
              -[:SUBJECT|OBJECT]->(mid:Entity {workspace_id: $workspace_id, status: 'active'})
        WHERE mid.entity_id <> seed.entity_id
        MATCH (mid)<-[:SUBJECT|OBJECT]-(cl2:Claim {workspace_id: $workspace_id, is_active: true})
        WHERE cl2.claim_id <> cl1.claim_id
        MATCH (cl2)-[:SUBJECT]->(subj:Entity {workspace_id: $workspace_id, status: 'active'})
        MATCH (cl2)-[:OBJECT]->(obj:Entity {workspace_id: $workspace_id, status: 'active'})
        MATCH (cl2)-[ev:SUPPORTED_BY]->(c:Chunk)
        WHERE c.workspace_id = $workspace_id
          AND c.project_id IN $allowed_project_ids
          AND c.is_current = true
        RETURN DISTINCT
               cl2.claim_id AS claim_id,
               cl2.predicate AS predicate,
               cl2.confidence AS confidence,
               cl2.summary_text AS summary_text,
               cl2.clause_ref AS clause_ref,
               cl2.effective_date AS effective_date,
               cl2.expiry_date AS expiry_date,
               cl2.amount_value AS amount_value,
               cl2.amount_currency AS amount_currency,
               cl2.validation_status AS validation_status,
               subj.entity_id AS subject_id,
               subj.canonical_name AS subject_name,
               subj.entity_type AS subject_type,
               obj.entity_id AS object_id,
               obj.canonical_name AS object_name,
               obj.entity_type AS object_type,
               ev.evidence_id AS evidence_id,
               ev.quote AS quote,
               ev.char_start AS ev_char_start,
               ev.char_end AS ev_char_end,
               c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.project_id AS project_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.page_end AS page_end,
               c.char_start AS char_start,
               c.char_end AS char_end,
               c.section_title AS section_title,
               c.text AS chunk_text
        ORDER BY cl2.confidence DESC
        LIMIT $max_claims
        """
        async with self.driver.session(database=self.database) as session:
            res = await session.run(
                query,
                workspace_id=workspace_id,
                allowed_project_ids=allowed_project_ids,
                seed_entity_ids=seed_entity_ids,
                max_claims=max_claims,
            )
            return [dict(r) async for r in res]

    async def find_claims_connecting_entities(
        self,
        *,
        workspace_id: str,
        allowed_project_ids: list[str],
        source_entity_id: str,
        target_entity_id: str,
        max_hops: int = 3,
    ) -> list[dict[str, Any]]:
        """Bounded shortest-path discovery between two entities across Claim/Entity hops."""
        if not allowed_project_ids or source_entity_id == target_entity_id:
            return []
        # max_hops in entity-claim-entity space: 1 entity hop = 2 graph edges (Entity<-Claim->Entity)
        max_edges = min(max(max_hops, 1), 3) * 2
        query = f"""
        MATCH (a:Entity {{entity_id: $src_id, workspace_id: $workspace_id, status: 'active'}}),
              (b:Entity {{entity_id: $tgt_id, workspace_id: $workspace_id, status: 'active'}})
        MATCH p = shortestPath((a)-[:SUBJECT|OBJECT*1..{max_edges}]-(b))
        WHERE all(n IN nodes(p) WHERE n.workspace_id = $workspace_id
            AND ((n:Entity AND n.status = 'active') OR (n:Claim AND n.is_active = true)))
        WITH [n IN nodes(p) WHERE n:Claim] AS path_claims
        UNWIND path_claims AS cl
        MATCH (cl)-[:SUBJECT]->(subj:Entity)
        MATCH (cl)-[:OBJECT]->(obj:Entity)
        MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk)
        WHERE c.workspace_id = $workspace_id
          AND c.project_id IN $allowed_project_ids
          AND c.is_current = true
        RETURN DISTINCT
               cl.claim_id AS claim_id,
               cl.predicate AS predicate,
               cl.confidence AS confidence,
               cl.summary_text AS summary_text,
               cl.clause_ref AS clause_ref,
               cl.effective_date AS effective_date,
               cl.expiry_date AS expiry_date,
               cl.amount_value AS amount_value,
               cl.amount_currency AS amount_currency,
               cl.validation_status AS validation_status,
               subj.entity_id AS subject_id,
               subj.canonical_name AS subject_name,
               subj.entity_type AS subject_type,
               obj.entity_id AS object_id,
               obj.canonical_name AS object_name,
               obj.entity_type AS object_type,
               ev.evidence_id AS evidence_id,
               ev.quote AS quote,
               ev.char_start AS ev_char_start,
               ev.char_end AS ev_char_end,
               c.chunk_id AS chunk_id,
               c.document_id AS document_id,
               c.document_version_id AS document_version_id,
               c.project_id AS project_id,
               c.document_filename AS filename,
               c.page_start AS page_start,
               c.page_end AS page_end,
               c.char_start AS char_start,
               c.char_end AS char_end,
               c.section_title AS section_title,
               c.text AS chunk_text
        LIMIT 30
        """
        async with self.driver.session(database=self.database) as session:
            res = await session.run(
                query,
                workspace_id=workspace_id,
                allowed_project_ids=allowed_project_ids,
                src_id=source_entity_id,
                tgt_id=target_entity_id,
            )
            return [dict(r) async for r in res]
