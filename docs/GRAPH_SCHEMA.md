# AEGIS GRAPH AUDITOR — Modelo del Grafo de Conocimiento (Neo4j 5.26 CE)

> **Motor:** Neo4j Community Edition `5.26-community`  
> **Driver / SDK:** `neo4j` (Python Driver oficial) + `neo4j-graphrag[ollama]`  
> **Principio rector:** Reificación de afirmaciones (`Claim`) con trazabilidad inmutable hasta `Chunk` -> `DocumentVersion` -> `Document` y aislamiento obligatorio por `workspace_id`.

---

## 1. Ontología del Grafo y Cadena de Trazabilidad

```mermaid
flowchart LR
    W["(:Workspace)\nworkspace_id"] -->|HAS_PROJECT| P["(:Project)\nproject_id, code"]
    P -->|HAS_DOCUMENT| D["(:Document)\ndocument_id, filename"]
    D -->|HAS_VERSION| DV["(:DocumentVersion)\nversion_id, sha256, is_current"]
    DV -->|HAS_CHUNK| C1["(:Chunk)\nchunk_id, page_start..end,\nchar_start..end, embedding[]"]
    C1 -->|NEXT_CHUNK| C2["(:Chunk)\nchunk_index + 1"]

    C1 -->|"MENTIONS\n{surface_form, char_start, char_end}"| E1["(:Entity)\nentity_id, canonical_name,\nentity_type, aliases[]"]
    C1 -->|"MENTIONS"| E2["(:Entity)\nentity_id, canonical_name,\nentity_type"]

    CL["(:Claim)\nclaim_id, predicate, confidence,\nextraction_model, validation_status,\neffective_date, amount_value, clause_ref"]
    CL -->|SUBJECT| E1
    CL -->|OBJECT| E2
    CL -->|"SUPPORTED_BY\n{evidence_id, quote, page_start,\nchar_start, char_end, verified_alignment}"| C1

    E3["(:Entity)\nstatus='merged'"] -->|"MERGED_INTO\n{merge_id, merged_by, merged_at}"| E1
```

### ¿Por qué reificar las relaciones como nodos `:Claim`?
Si modeláramos una relación únicamente como una arista directa `(EmpresaAlfa)-[:PROVEEDOR_DE]->(ProyectoX)`:
- Perderíamos procedencia cuando 4 documentos distintos respaldan la misma relación (con páginas y citas diferentes).
- No podríamos representar de forma limpia dos documentos que **se contradicen** sobre la misma pareja de entidades (ej. penalización del 5% en `Contrato_001.pdf` pág. 12 vs. 12% en `Anexo_003.pdf` pág. 4).
- No podríamos auditar el estado de validación (`unverified`, `verified`, `disputed`, `rejected`) ni la versión del modelo extractor por afirmación.

Con el patrón **Claim-as-Node**:
1. Una misma afirmación corroborada por múltiples documentos agrupa múltiples aristas `(:Claim)-[:SUPPORTED_BY {evidence_id, quote, page_start, char_start, char_end}]->(:Chunk)`.
2. Dos afirmaciones contradictorias comparten `(SUBJECT, predicate, OBJECT)` pero difieren en `qualifiers_hash` (`amount_value`, `effective_date`, `clause_ref`), permitiendo detectar inconsistencias en milisegundos mediante Cypher determinista.
3. En la visualización de Cytoscape.js, las afirmaciones pueden proyectarse como aristas ricas entre entidades (con badge de número de evidencias y estado de disputa) o expandirse en modo auditoría mostrando los nodos `Claim` y `Document` de respaldo.

---

## 2. Especificación de Nodos y Propiedades

### 2.1 `:Workspace` y `:Project`
- **`:Workspace`**: `workspace_id` (UUID, UNIQUE), `organization_id` (UUID), `name` (STRING), `created_at` (DATETIME).
- **`:Project`**: `project_id` (UUID, UNIQUE), `workspace_id` (UUID), `name` (STRING), `code` (STRING), `status` (STRING).

### 2.2 `:Document` y `:DocumentVersion`
- **`:Document`**: `document_id` (UUID, UNIQUE), `workspace_id` (UUID), `project_id` (UUID), `original_filename` (STRING), `classification` (STRING), `is_deleted` (BOOLEAN), `created_at` (DATETIME).
- **`:DocumentVersion`**: `version_id` (UUID, UNIQUE), `document_id` (UUID), `workspace_id` (UUID), `project_id` (UUID), `version_number` (INTEGER), `sha256_hash` (STRING), `is_current` (BOOLEAN), `page_count` (INTEGER), `extraction_model` (STRING), `embedding_model` (STRING), `embedding_model_version` (STRING), `embedding_dim` (INTEGER), `created_at` (DATETIME).

### 2.3 `:Chunk` (Unidad Vectorial, Léxica y de Procedencia)
| Propiedad | Tipo | Descripción |
| :--- | :--- | :--- |
| `chunk_id` | `STRING (UUID)` | Clave única global (`IS UNIQUE`). |
| `workspace_id` | `STRING (UUID)` | Obligatoria para aislamiento multi-tenant. |
| `project_id` | `STRING (UUID)` | Permite filtrado por proyecto autorizado. |
| `document_id` | `STRING (UUID)` | Vínculo directo al documento padre. |
| `document_version_id` | `STRING (UUID)` | Vínculo inmutable a la versión exacta. |
| `document_filename` | `STRING` | Desnormalización controlada para render rápido de evidencias. |
| `page_start` / `page_end` | `INTEGER` | Rango exacto de páginas (1-indexed). |
| `char_start` / `char_end` | `INTEGER` | Offsets absolutos dentro de la página inicial/texto extraído para resaltado exacto. |
| `chunk_index` | `INTEGER` | Orden secuencial dentro de la versión (`0..N-1`). |
| `section_title` | `STRING` | Encabezado o cláusula padre detectada (ej. `"CLÁUSULA 8. PENALIZACIONES"`). |
| `section_type` | `STRING` | `heading`, `clause`, `paragraph`, `table`, `list`, `appendix`. |
| `text` | `STRING` | Texto limpio fiel al original. |
| `text_hash` | `STRING` | SHA-256 del fragmento (evita recalcular embeddings en re-ingestas sin cambios). |
| `is_current` | `BOOLEAN` | `true` solo para la versión vigente no eliminada del documento. |
| `embedding` | `LIST<FLOAT>` | Vector denso normalizado L2. |
| `embedding_model` | `STRING` | Nombre del modelo (ej. `bge-m3`). |
| `embedding_model_version` | `STRING` | Digest exacto del modelo en Ollama. |
| `embedding_dim` | `INTEGER` | Dimensión verificada (ej. `1024`). |

### 2.4 `:Entity` (Taxonomía Controlada + Resolución de Entidades)
Tipos soportados en `entity_type`:
`PERSON`, `COMPANY`, `ORGANIZATION`, `SUPPLIER`, `CLIENT`, `PROJECT`, `CONTRACT`, `CLAUSE`, `DATE`, `LOCATION`, `MONEY_AMOUNT`, `PRODUCT`, `REGULATION`, `EVENT`, `DEPENDENCY`, `OBLIGATION`.

| Propiedad | Tipo | Descripción |
| :--- | :--- | :--- |
| `entity_id` | `STRING (UUID)` | Clave única global (`IS UNIQUE`). |
| `workspace_id` | `STRING (UUID)` | Las entidades nunca se comparten entre workspaces distintos. |
| `canonical_name` | `STRING` | Nombre preferente mostrado en UI. |
| `normalized_name` | `STRING` | Forma normalizada determinista (sin acentos, minúsculas, sufijos societarios normalizados). |
| `entity_type` | `STRING` | Tipo de la taxonomía controlada. |
| `aliases` | `LIST<STRING>` | Lista de variantes observadas (`["Microsoft Corporation", "Microsoft Corp.", "Microsoft"]`). |
| `aliases_text` | `STRING` | Alias concatenados para indexación Full-Text Lucene. |
| `status` | `STRING` | `active` o `merged` (cuando fue fusionada mediante `[:MERGED_INTO]`). |
| `mention_count` | `INTEGER` | Frecuencia total de apariciones en fragmentos activos. |
| `document_count` | `INTEGER` | Número de documentos distintos donde aparece. |
| `name_embedding` | `LIST<FLOAT>` | Embedding de `canonical_name + entity_type` para Entity Resolution semántico. |
| `embedding_model` | `STRING` | Modelo usado para `name_embedding`. |
| `created_at` / `updated_at` | `DATETIME` | Trazabilidad temporal. |

### 2.5 `:Claim` (Afirmación Verificable)
| Propiedad | Tipo | Descripción |
| :--- | :--- | :--- |
| `claim_id` | `STRING (UUID)` | Clave única global (`IS UNIQUE`). |
| `workspace_id` | `STRING (UUID)` | Aislamiento estricto. |
| `project_id` | `STRING (UUID)` | Proyecto principal (y los proyectos de sus chunks de respaldo). |
| `predicate` | `STRING` | Predicado normalizado (ej. `PROVEEDOR_DE`, `SUJETO_A_PENALIZACION`, `DEPENDE_DE`, `VENCE_EN`, `OBLIGADO_A`, `REGIDO_POR`). |
| `qualifiers_hash` | `STRING` | Hash determinista de `(subject_id, predicate, object_id, effective_date, amount_value, clause_ref)` para agrupar evidencias equivalentes sin mezclar contradicciones. |
| `confidence` | `FLOAT` | Confianza calibrada `[0.0, 1.0]`. |
| `extraction_method` | `STRING` | `llm_structured_v1`, `rule_based`, `human_curated`. |
| `extraction_model` | `STRING` | Modelo LLM + versión. |
| `extracted_at` | `DATETIME` | Fecha de extracción UTC. |
| `validation_status` | `STRING` | `unverified`, `verified`, `disputed`, `rejected`. |
| `effective_date` / `expiry_date` | `STRING (ISO-8601)` | Fechas normalizadas para análisis temporal e inconsistencias. |
| `amount_value` / `amount_currency` | `FLOAT` / `STRING` | Monto económico normalizado (ej. `150000.0`, `USD`). |
| `clause_ref` | `STRING` | Identificador de cláusula (ej. `Cláusula 14.2`). |
| `summary_text` | `STRING` | Resumen factual conciso de la afirmación. |
| `evidence_count` | `INTEGER` | Número de aristas `[:SUPPORTED_BY]` activas. |
| `is_active` | `BOOLEAN` | `true` mientras exista al menos un chunk vigente que la respalde. |

---

## 3. DDL Verificado para Neo4j 5.26 Community Edition

> **Restricción CE validada contra documentación oficial:** Neo4j Community Edition **solo soporta constraints `IS UNIQUE`** (no `IS NODE KEY`, `IS NOT NULL` ni `IS :: TYPE`). La integridad de campos obligatorios y tipos se garantiza en el validador Pydantic del `GraphRepository`.

```cypher
// ============================================================
// 1. UNIQUENESS CONSTRAINTS (100% Compatibles con Neo4j 5.26 CE)
// ============================================================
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

// ============================================================
// 2. RANGE & COMPOSITE INDEXES (Aislamiento Multi-Tenant Rápido)
// ============================================================
CREATE INDEX chunk_scope_idx IF NOT EXISTS
FOR (c:Chunk) ON (c.workspace_id, c.project_id, c.is_current);

CREATE INDEX chunk_version_order_idx IF NOT EXISTS
FOR (c:Chunk) ON (c.document_version_id, c.chunk_index);

CREATE INDEX entity_workspace_norm_idx IF NOT EXISTS
FOR (e:Entity) ON (e.workspace_id, e.status, e.normalized_name, e.entity_type);

CREATE INDEX claim_workspace_pred_idx IF NOT EXISTS
FOR (cl:Claim) ON (cl.workspace_id, cl.is_active, cl.predicate);

CREATE INDEX claim_dedup_idx IF NOT EXISTS
FOR (cl:Claim) ON (cl.workspace_id, cl.qualifiers_hash);

// ============================================================
// 3. FULL-TEXT INDEXES (Apache Lucene — Recuperación Léxica)
// ============================================================
CREATE FULLTEXT INDEX chunk_fulltext_idx IF NOT EXISTS
FOR (c:Chunk) ON EACH [c.text, c.section_title];

CREATE FULLTEXT INDEX entity_fulltext_idx IF NOT EXISTS
FOR (e:Entity) ON EACH [e.canonical_name, e.normalized_name, e.aliases_text];

CREATE FULLTEXT INDEX claim_fulltext_idx IF NOT EXISTS
FOR (cl:Claim) ON EACH [cl.predicate, cl.summary_text, cl.clause_ref];

// ============================================================
// 4. VECTOR INDEXES (Versionados por Modelo y Dimensión)
//    Ejemplo por defecto: bge-m3 (1024 dims, cosine).
//    Si cambia el modelo (ej. nomic-embed-text -> 768), el
//    IndexManager crea un índice dedicado sin mezclar vectores.
// ============================================================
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
```

---

## 4. Catálogo de Consultas Cypher Parametrizadas Reutilizables

Todas las operaciones de recuperación usan exclusivamente plantillas auditadas y parametrizadas (cero generación libre de Cypher por LLM).

### 4.1 Búsqueda Vectorial con Aislamiento Multi-Tenant y Fallback Anti-Starvation
```cypher
// Paso 1: HNSW con over-fetching adaptativo y filtro estricto de workspace/proyecto/modelo
CALL db.index.vector.queryNodes($vector_index_name, $k_fetch, $query_embedding)
YIELD node AS c, score
WHERE c.workspace_id = $workspace_id
  AND c.project_id IN $allowed_project_ids
  AND c.is_current = true
  AND c.embedding_model = $embedding_model
RETURN c.chunk_id AS chunk_id,
       c.document_id AS document_id,
       c.document_version_id AS document_version_id,
       c.document_filename AS filename,
       c.page_start AS page_start,
       c.page_end AS page_end,
       c.char_start AS char_start,
       c.char_end AS char_end,
       c.section_title AS section_title,
       c.text AS text,
       score AS vector_score
ORDER BY vector_score DESC
LIMIT $top_k;
```
*Fallback automático si la consulta anterior devuelve `< $top_k` resultados (evita inanición de workspaces pequeños frente a workspaces grandes en índice compartido):*
```cypher
MATCH (c:Chunk)
WHERE c.workspace_id = $workspace_id
  AND c.project_id IN $allowed_project_ids
  AND c.is_current = true
  AND c.embedding_model = $embedding_model
  AND c.embedding IS NOT NULL
WITH c, vector.similarity.cosine(c.embedding, $query_embedding) AS vector_score
WHERE vector_score >= $min_score
RETURN c.chunk_id AS chunk_id, c.document_id AS document_id,
       c.document_version_id AS document_version_id, c.document_filename AS filename,
       c.page_start AS page_start, c.page_end AS page_end,
       c.char_start AS char_start, c.char_end AS char_end,
       c.section_title AS section_title, c.text AS text, vector_score
ORDER BY vector_score DESC
LIMIT $top_k;
```

### 4.2 Búsqueda Léxica Full-Text (Cláusulas, Códigos, Nombres Exactos)
```cypher
CALL db.index.fulltext.queryNodes('chunk_fulltext_idx', $escaped_lucene_query)
YIELD node AS c, score
WHERE c.workspace_id = $workspace_id
  AND c.project_id IN $allowed_project_ids
  AND c.is_current = true
RETURN c.chunk_id AS chunk_id, c.document_id AS document_id,
       c.document_version_id AS document_version_id, c.document_filename AS filename,
       c.page_start AS page_start, c.page_end AS page_end,
       c.char_start AS char_start, c.char_end AS char_end,
       c.section_title AS section_title, c.text AS text, score AS fulltext_score
ORDER BY fulltext_score DESC
LIMIT $top_k;
```

### 4.3 Exploración Multi-Documento de Afirmaciones y Evidencias (Ej. Proveedores y Penalizaciones del Proyecto X)
```cypher
MATCH (seed:Entity)
WHERE seed.workspace_id = $workspace_id
  AND seed.status = 'active'
  AND seed.entity_id IN $seed_entity_ids
MATCH (seed)<-[:SUBJECT|OBJECT]-(cl:Claim)-[:SUBJECT|OBJECT]->(neighbor:Entity)
WHERE cl.workspace_id = $workspace_id
  AND cl.is_active = true
  AND neighbor.workspace_id = $workspace_id
  AND neighbor.status = 'active'
  AND neighbor.entity_id <> seed.entity_id
MATCH (cl)-[ev:SUPPORTED_BY]->(c:Chunk)
WHERE c.workspace_id = $workspace_id
  AND c.project_id IN $allowed_project_ids
  AND c.is_current = true
RETURN seed.entity_id AS seed_id, seed.canonical_name AS seed_name,
       cl.claim_id AS claim_id, cl.predicate AS predicate,
       cl.confidence AS confidence, cl.summary_text AS summary_text,
       cl.clause_ref AS clause_ref, cl.amount_value AS amount_value,
       cl.effective_date AS effective_date,
       neighbor.entity_id AS neighbor_id, neighbor.canonical_name AS neighbor_name,
       neighbor.entity_type AS neighbor_type,
       ev.evidence_id AS evidence_id, ev.quote AS quote,
       c.chunk_id AS chunk_id, c.document_id AS document_id,
       c.document_version_id AS document_version_id, c.document_filename AS filename,
       c.page_start AS page_start, c.page_end AS page_end,
       c.char_start AS char_start, c.char_end AS char_end
ORDER BY cl.confidence DESC
LIMIT $max_claims;
```

### 4.4 Detección de Relaciones Ocultas entre Documentos Distintos
```cypher
MATCH (e:Entity)<-[:MENTIONS]-(c1:Chunk),
      (e)<-[:MENTIONS]-(c2:Chunk)
WHERE e.workspace_id = $workspace_id AND e.status = 'active'
  AND c1.workspace_id = $workspace_id AND c1.project_id IN $allowed_project_ids AND c1.is_current = true
  AND c2.workspace_id = $workspace_id AND c2.project_id IN $allowed_project_ids AND c2.is_current = true
  AND c1.document_id < c2.document_id
WITH e, collect(DISTINCT c1.document_id) + collect(DISTINCT c2.document_id) AS docs
WHERE size(docs) >= 2
MATCH (cl:Claim)-[:SUBJECT|OBJECT]->(e)
WHERE cl.workspace_id = $workspace_id AND cl.is_active = true
RETURN e.entity_id AS entity_id, e.canonical_name AS canonical_name,
       e.entity_type AS entity_type, count(DISTINCT cl) AS claim_count,
       size(docs) AS shared_documents_count
ORDER BY shared_documents_count DESC, claim_count DESC
LIMIT $limit;
```
