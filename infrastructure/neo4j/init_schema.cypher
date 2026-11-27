// =============================================================================
// AEGIS GRAPH AUDITOR — Neo4j 5.26 Community Edition Schema Initialization
// Strictly Community-Edition compatible (IS UNIQUE + Range + Full-Text + Vector).
// Idempotent: safe to re-run on startup.
// =============================================================================

// --- 1. Uniqueness Constraints ---
CREATE CONSTRAINT workspace_id_unique IF NOT EXISTS
FOR (w:Workspace) REQUIRE w.workspace_id IS UNIQUE;

CREATE CONSTRAINT project_id_unique IF NOT EXISTS
FOR (p:Project) REQUIRE p.project_id IS UNIQUE;

CREATE CONSTRAINT document_id_unique IF NOT EXISTS
FOR (d:Document) REQUIRE d.document_id IS UNIQUE;

CREATE CONSTRAINT document_version_id_unique IF NOT EXISTS
FOR (dv:DocumentVersion) REQUIRE dv.version_id IS UNIQUE;

CREATE CONSTRAINT chunk_id_unique IF NOT EXISTS
FOR (c:Chunk) REQUIRE c.chunk_id IS UNIQUE;

CREATE CONSTRAINT entity_id_unique IF NOT EXISTS
FOR (e:Entity) REQUIRE e.entity_id IS UNIQUE;

CREATE CONSTRAINT claim_id_unique IF NOT EXISTS
FOR (cl:Claim) REQUIRE cl.claim_id IS UNIQUE;

// --- 2. Composite & Multi-Tenant Range Indexes ---
CREATE INDEX chunk_scope_idx IF NOT EXISTS
FOR (c:Chunk) ON (c.workspace_id, c.project_id, c.is_current);

CREATE INDEX chunk_version_order_idx IF NOT EXISTS
FOR (c:Chunk) ON (c.document_version_id, c.chunk_index);

CREATE INDEX chunk_text_hash_idx IF NOT EXISTS
FOR (c:Chunk) ON (c.workspace_id, c.text_hash, c.embedding_model);

CREATE INDEX entity_workspace_norm_idx IF NOT EXISTS
FOR (e:Entity) ON (e.workspace_id, e.status, e.normalized_name, e.entity_type);

CREATE INDEX claim_workspace_pred_idx IF NOT EXISTS
FOR (cl:Claim) ON (cl.workspace_id, cl.is_active, cl.predicate);

CREATE INDEX claim_dedup_idx IF NOT EXISTS
FOR (cl:Claim) ON (cl.workspace_id, cl.qualifiers_hash);

// --- 3. Full-Text Indexes (Apache Lucene) ---
CREATE FULLTEXT INDEX chunk_fulltext_idx IF NOT EXISTS
FOR (c:Chunk) ON EACH [c.text, c.section_title];

CREATE FULLTEXT INDEX entity_fulltext_idx IF NOT EXISTS
FOR (e:Entity) ON EACH [e.canonical_name, e.normalized_name, e.aliases_text];

CREATE FULLTEXT INDEX claim_fulltext_idx IF NOT EXISTS
FOR (cl:Claim) ON EACH [cl.predicate, cl.summary_text, cl.clause_ref];

// --- 4. Default Vector Indexes (Versioned by Embedding Model + Dimension) ---
// Default multilingual model: bge-m3 (1024 dimensions, cosine similarity)
CREATE VECTOR INDEX chunk_vec_bge_m3_1024 IF NOT EXISTS
FOR (c:Chunk) ON (c.embedding)
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 1024,
    `vector.similarity_function`: 'cosine'
  }
};

CREATE VECTOR INDEX entity_vec_bge_m3_1024 IF NOT EXISTS
FOR (e:Entity) ON (e.name_embedding)
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 1024,
    `vector.similarity_function`: 'cosine'
  }
};
