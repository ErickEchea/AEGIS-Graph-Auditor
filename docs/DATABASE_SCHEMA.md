# AEGIS GRAPH AUDITOR — Modelo Relacional de PostgreSQL 16

> **Motor:** PostgreSQL 16 (`postgres:16-alpine`)  
> **ORM / Migraciones:** SQLAlchemy 2.0 (Async + Sync) + Alembic  
> **Convenciones:** Claves primarias `UUID` (v4/v7), timestamps `TIMESTAMPTZ` en UTC, aislamiento explícito por `workspace_id`, borrado lógico (`is_deleted`) en documentos para preservar trazabilidad de auditoría.

---

## 1. Diagrama Entidad-Relación (ERD)

```mermaid
erDiagram
    organizations ||--o{ users : "pertenece"
    organizations ||--o{ workspaces : "contiene"
    users ||--o{ user_sessions : "mantiene"
    users ||--o{ password_reset_tokens : "solicita"
    users ||--o{ workspace_members : "participa"
    workspaces ||--o{ workspace_members : "autoriza"
    workspaces ||--o{ projects : "agrupa"
    projects ||--o{ documents : "contiene"
    documents ||--o{ document_versions : "versiona"
    document_versions ||--o{ ingestion_jobs : "procesa"
    ingestion_jobs ||--o{ ingestion_job_events : "registra"
    workspaces ||--o{ entity_merge_candidates : "propone"
    workspaces ||--o{ entity_merge_history : "audita"
    workspaces ||--o{ query_sessions : "aloja"
    query_sessions ||--o{ query_runs : "ejecuta"
    query_runs ||--o{ query_citations : "fundamenta"
    document_versions ||--o{ query_citations : "respalda"
    workspaces ||--o{ audit_findings : "descubre"
    workspaces ||--o{ reports : "genera"
    organizations ||--o{ audit_logs : "traza"
```

---

## 2. Tipos ENUM Controlados

| ENUM PostgreSQL | Valores Permitidos |
| :--- | :--- |
| `user_role_enum` | `admin`, `analyst`, `viewer` |
| `org_status_enum` | `active`, `suspended` |
| `project_status_enum` | `active`, `archived` |
| `document_classification_enum` | `contract`, `addendum`, `technical_report`, `policy`, `invoice`, `correspondence`, `other` |
| `pipeline_status_enum` | `QUEUED`, `VALIDATING`, `EXTRACTING`, `CHUNKING`, `EMBEDDING`, `ENTITY_EXTRACTION`, `ENTITY_RESOLUTION`, `GRAPH_BUILDING`, `INDEXING`, `COMPLETED`, `PARTIAL`, `FAILED`, `CANCELLED` |
| `merge_candidate_status_enum` | `pending`, `approved`, `rejected` |
| `finding_type_enum` | `clause_similarity`, `inconsistency`, `hidden_relationship`, `temporal_conflict` |
| `finding_severity_enum` | `info`, `low`, `medium`, `high`, `critical` |
| `finding_status_enum` | `open`, `reviewed`, `confirmed`, `dismissed` |
| `report_status_enum` | `queued`, `generating`, `completed`, `failed` |

---

## 3. Definición Detallada de Tablas

### 3.1 Identidad, Sesiones y Multi-Tenancy

#### `organizations`
| Columna | Tipo | Restricciones | Descripción |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Identificador único de organización. |
| `name` | `VARCHAR(160)` | `NOT NULL` | Nombre legal o comercial. |
| `slug` | `VARCHAR(80)` | `NOT NULL, UNIQUE` | Identificador URL seguro. |
| `status` | `org_status_enum` | `NOT NULL DEFAULT 'active'` | Estado operativo. |
| `settings_json` | `JSONB` | `NOT NULL DEFAULT '{}'` | Límites de carga, retención y políticas. |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Timestamps UTC. |

#### `users`
| Columna | Tipo | Restricciones | Descripción |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | ID único del usuario. |
| `organization_id` | `UUID` | `FK -> organizations.id, NOT NULL` | Aislamiento organizacional. |
| `email` | `VARCHAR(255)` | `NOT NULL, UNIQUE` | Correo normalizado en minúsculas. |
| `full_name` | `VARCHAR(160)` | `NOT NULL` | Nombre completo. |
| `password_hash` | `TEXT` | `NOT NULL` | Hash Argon2id (`pwdlib[argon2]`). |
| `role` | `user_role_enum` | `NOT NULL DEFAULT 'viewer'` | Rol global en la organización. |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Permite deshabilitación inmediata. |
| `failed_login_attempts` | `INTEGER` | `NOT NULL DEFAULT 0` | Contador anti fuerza bruta. |
| `locked_until` | `TIMESTAMPTZ` | `NULL` | Bloqueo temporal tras intentos fallidos. |
| `last_login_at` | `TIMESTAMPTZ` | `NULL` | Último acceso exitoso. |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Timestamps UTC. |

#### `user_sessions` (Rotación y Revocación de Refresh Tokens)
| Columna | Tipo | Restricciones | Descripción |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | ID de sesión. |
| `user_id` | `UUID` | `FK -> users.id ON DELETE CASCADE` | Propietario de la sesión. |
| `token_family_id` | `UUID` | `NOT NULL, INDEX` | Familia de rotación; si se detecta reuso de un token revocado se revoca toda la familia. |
| `refresh_token_hash` | `CHAR(64)` | `NOT NULL, UNIQUE` | SHA-256 del refresh token opaco (nunca se almacena en claro). |
| `csrf_token_hash` | `CHAR(64)` | `NOT NULL` | Hash del token CSRF vinculado a la sesión. |
| `user_agent` | `VARCHAR(512)` | `NULL` | Dispositivo/cliente. |
| `ip_address` | `INET` | `NULL` | Dirección IP origen. |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Expiración absoluta. |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | Timestamp de revocación o rotación. |
| `replaced_by_session_id` | `UUID` | `FK -> user_sessions.id, NULL` | Enlace a la sesión sucesora tras rotación. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Creación. |

#### `password_reset_tokens`
| Columna | Tipo | Restricciones | Descripción |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | ID del token de recuperación. |
| `user_id` | `UUID` | `FK -> users.id ON DELETE CASCADE` | Usuario objetivo. |
| `token_hash` | `CHAR(64)` | `NOT NULL, UNIQUE` | SHA-256 del token de un solo uso. |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Expiración corta (30 min). |
| `used_at` | `TIMESTAMPTZ` | `NULL` | Marca de consumo. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | Creación. |

#### `workspaces` y `workspace_members`
- **`workspaces`**: `id (PK)`, `organization_id (FK)`, `name`, `slug`, `description`, `default_llm_model`, `default_embedding_model`, `default_embedding_dim`, `chunk_size (INT DEFAULT 900)`, `chunk_overlap (INT DEFAULT 150)`, `created_by (FK users)`, `created_at`, `updated_at`. Restricción `UNIQUE (organization_id, slug)`.
- **`workspace_members`**: `id (PK)`, `workspace_id (FK)`, `user_id (FK)`, `role (user_role_enum)`, `created_at`. Restricción `UNIQUE (workspace_id, user_id)`.
- **`projects`**: `id (PK)`, `workspace_id (FK)`, `name`, `code`, `description`, `status (project_status_enum)`, `created_by (FK users)`, `created_at`, `updated_at`. Restricción `UNIQUE (workspace_id, code)`.

---

### 3.2 Gestión Documental, Versionado e Ingesta

#### `documents`
| Columna | Tipo | Restricciones | Descripción |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Identificador lógico del documento (espejado en Neo4j `:Document`). |
| `workspace_id` | `UUID` | `FK -> workspaces.id, NOT NULL, INDEX` | Aislamiento estricto por workspace. |
| `project_id` | `UUID` | `FK -> projects.id, NOT NULL, INDEX` | Proyecto al que pertenece. |
| `original_filename` | `VARCHAR(255)` | `NOT NULL` | Nombre original sanitizado para visualización. |
| `classification` | `document_classification_enum` | `NOT NULL DEFAULT 'other'` | Clasificación documental. |
| `current_version_id` | `UUID` | `NULL` (FK diferida a `document_versions.id`) | Apunta a la versión vigente. |
| `status` | `pipeline_status_enum` | `NOT NULL DEFAULT 'QUEUED'` | Estado agregado de la versión vigente. |
| `uploaded_by` | `UUID` | `FK -> users.id, NOT NULL` | Usuario responsable inicial. |
| `is_deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Borrado lógico controlado (oculta de recuperación y purga nodos en Neo4j). |
| `deleted_at` / `deleted_by` | `TIMESTAMPTZ` / `UUID` | `NULL` | Trazabilidad de eliminación. |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Timestamps UTC. |

#### `document_versions` (Trazabilidad Inmutable de Binarios y Modelos)
| Columna | Tipo | Restricciones | Descripción |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Identificador inmutable de versión (espejado en Neo4j `:DocumentVersion`). |
| `document_id` | `UUID` | `FK -> documents.id, NOT NULL` | Documento padre. |
| `workspace_id` | `UUID` | `FK -> workspaces.id, NOT NULL` | Redundancia intencional para índices compuestos de seguridad. |
| `project_id` | `UUID` | `FK -> projects.id, NOT NULL` | Ámbito de detección de duplicados. |
| `version_number` | `INTEGER` | `NOT NULL` | Secuencial `1, 2, 3...`; `UNIQUE (document_id, version_number)`. |
| `storage_key` | `VARCHAR(255)` | `NOT NULL, UNIQUE` | Ruta relativa generada con UUIDv4 fuera del webroot. |
| `verified_mime_type` | `VARCHAR(120)` | `NOT NULL` | MIME verificado por firma binaria (magic bytes). |
| `file_extension` | `VARCHAR(16)` | `NOT NULL` | Extensión normalizada (`pdf`, `docx`, `txt`, `md`). |
| `file_size_bytes` | `BIGINT` | `NOT NULL` | Tamaño exacto validado. |
| `sha256_hash` | `CHAR(64)` | `NOT NULL` | Integridad y detección de duplicados (`INDEX (workspace_id, project_id, sha256_hash)`). |
| `page_count` | `INTEGER` | `NULL` | Total de páginas detectadas. |
| `unreadable_pages_count` | `INTEGER` | `NOT NULL DEFAULT 0` | Si `> 0`, el estado final nunca puede ser `COMPLETED` sino `PARTIAL`. |
| `ocr_applied` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Indica uso de Tesseract OCR. |
| `extraction_model` | `VARCHAR(120)` | `NULL` | Modelo LLM exacto + digest utilizado para NER/RE. |
| `embedding_model` | `VARCHAR(120)` | `NULL` | Modelo de embeddings exacto utilizado. |
| `embedding_model_version` | `VARCHAR(120)` | `NULL` | Digest/versión reportada por Ollama `/api/show`. |
| `embedding_dim` | `INTEGER` | `NULL` | Dimensión vectorial verificada (ej. 1024 o 768). |
| `pipeline_version` | `VARCHAR(32)` | `NOT NULL DEFAULT '1.0.0'` | Permite re-procesamiento selectivo cuando cambia el chunker o prompt. |
| `chunk_count` / `entity_count` / `claim_count` | `INTEGER` | `NOT NULL DEFAULT 0` | Métricas de extracción verificadas. |
| `status` | `pipeline_status_enum` | `NOT NULL DEFAULT 'QUEUED'` | Estado de procesamiento de esta versión. |
| `metadata_json` | `JSONB` | `NOT NULL DEFAULT '{}'` | Metadatos extraídos (autor PDF, fechas de documento, páginas fallidas). |
| `uploaded_by` | `UUID` | `FK -> users.id, NOT NULL` | Usuario que subió esta versión. |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Timestamps UTC. |

#### `ingestion_jobs` y `ingestion_job_events`
- **`ingestion_jobs`**: `id (PK)`, `workspace_id (FK)`, `project_id (FK)`, `document_id (FK)`, `document_version_id (FK)`, `celery_task_id (VARCHAR)`, `status (pipeline_status_enum)`, `current_stage (VARCHAR)`, `progress_pct (SMALLINT 0..100)`, `checkpoint_json (JSONB)` (persiste artefactos/índices completados para reanudación idempotente tras fallos), `attempt_count`, `max_attempts (DEFAULT 3)`, `error_code`, `error_message`, `metrics_json (JSONB)`, `started_at`, `completed_at`, `created_by (FK)`, `created_at`, `updated_at`.
- **`ingestion_job_events`**: `id (BIGSERIAL PK)`, `job_id (FK ingestion_jobs.id ON DELETE CASCADE)`, `stage`, `status`, `message`, `details_json (JSONB)`, `created_at`.

---

### 3.3 Resolución de Entidades, Consultas GraphRAG y Citas Verificables

#### `entity_merge_candidates` y `entity_merge_history`
- **`entity_merge_candidates`**: `id (PK)`, `workspace_id (FK)`, `source_entity_neo4j_id (UUID)`, `target_entity_neo4j_id (UUID)`, `source_name`, `target_name`, `entity_type`, `similarity_score (DOUBLE PRECISION)`, `match_reason (VARCHAR)`, `status (merge_candidate_status_enum DEFAULT 'pending')`, `reviewed_by (FK users NULL)`, `reviewed_at`, `created_at`. `UNIQUE (workspace_id, source_entity_neo4j_id, target_entity_neo4j_id)`.
- **`entity_merge_history`**: `id (PK)`, `workspace_id (FK)`, `source_entity_neo4j_id (UUID)`, `target_entity_neo4j_id (UUID)`, `source_snapshot_json (JSONB)`, `relinked_claims_count`, `relinked_mentions_count`, `merge_mode (VARCHAR: deterministic | manual_approved)`, `merged_by (FK users NULL)`, `merged_at`, `rolled_back_at (TIMESTAMPTZ NULL)`.

#### `query_sessions`, `query_runs` y `query_citations`
- **`query_sessions`**: `id (PK)`, `workspace_id (FK)`, `project_id (FK NULL)`, `user_id (FK)`, `title`, `created_at`, `updated_at`.
- **`query_runs`**: `id (PK)`, `session_id (FK)`, `workspace_id (FK)`, `project_id (FK NULL)`, `user_id (FK)`, `question_text (TEXT)`, `parsed_intent_json (JSONB)`, `retrieval_config_json (JSONB)`, `answer_markdown (TEXT)`, `structured_findings_json (JSONB)`, `confidence_score (DOUBLE PRECISION)`, `limitations_text (TEXT)`, `has_sufficient_evidence (BOOLEAN)`, `llm_model`, `embedding_model`, `vector_hits_count`, `fulltext_hits_count`, `graph_nodes_count`, `latency_ms (INTEGER)`, `subgraph_snapshot_json (JSONB)`, `created_at`.
- **`query_citations`** *(clave de trazabilidad verificada por backend)*:
  - `id (UUID PK)`, `query_run_id (FK query_runs.id ON DELETE CASCADE)`, `workspace_id (FK)`, `document_id (FK documents.id)`, `document_version_id (FK document_versions.id)`, `chunk_neo4j_id (UUID NOT NULL)`, `claim_neo4j_id (UUID NULL)`, `evidence_neo4j_id (UUID NULL)`, `citation_label (VARCHAR(16))` (ej. `E1`), `page_start (INT)`, `page_end (INT)`, `char_start (INT)`, `char_end (INT)`, `quote_excerpt (TEXT NOT NULL)`, `relevance_score (DOUBLE PRECISION)`, `created_at`.

---

### 3.4 Auditoría Inteligente, Informes, Observabilidad y Configuración

- **`audit_findings`**: `id (PK)`, `workspace_id (FK)`, `project_id (FK NULL)`, `finding_type`, `severity`, `title`, `summary`, `analysis_json (JSONB)` (diffs de cláusulas, pares de valores contradictorios, rutas ocultas, secuencia temporal), `evidences_json (JSONB)` (referencias verificadas con `document_id`, `version_id`, `chunk_id`, `page_start`, `quote`), `confidence_score`, `status`, `created_by`, `reviewed_by`, `created_at`, `updated_at`.
- **`reports`**: `id (PK)`, `workspace_id (FK)`, `project_id (FK NULL)`, `title`, `report_type`, `parameters_json (JSONB)`, `status`, `storage_key (VARCHAR NULL)`, `file_size_bytes`, `sha256_hash`, `generated_by (FK)`, `created_at`, `completed_at`.
- **`audit_logs`**: `id (BIGSERIAL PK)`, `correlation_id (UUID NOT NULL)`, `organization_id (UUID NULL)`, `workspace_id (UUID NULL)`, `user_id (UUID NULL)`, `action (VARCHAR(120) NOT NULL)`, `resource_type (VARCHAR(64))`, `resource_id (VARCHAR(64))`, `outcome (VARCHAR(24) NOT NULL)`, `ip_address (INET)`, `user_agent (VARCHAR(512))`, `duration_ms (INTEGER)`, `metadata_json (JSONB DEFAULT '{}')`, `created_at (TIMESTAMPTZ NOT NULL)`. Índices en `(workspace_id, created_at DESC)`, `(user_id, created_at DESC)`, `(correlation_id)`.
- **`system_settings`**: `id (UUID PK)`, `scope (VARCHAR(24): global | workspace)`, `scope_id (UUID NULL)`, `key (VARCHAR(120))`, `value_json (JSONB)`, `updated_by (FK users NULL)`, `updated_at`. `UNIQUE (scope, COALESCE(scope_id, '00000000-0000-0000-0000-000000000000'::uuid), key)`.

---

## 4. Consistencia entre PostgreSQL y Neo4j

1. **PostgreSQL es la fuente de verdad transaccional** para identidad, permisos, estados de procesamiento y registro de documentos/versiones.
2. **Identificadores compartidos deterministas**: `workspace_id`, `project_id`, `document_id` y `document_version_id` son los mismos UUID en PostgreSQL y Neo4j.
3. **Eliminación controlada de documentos**: al eliminar un documento, primero se marca `documents.is_deleted = TRUE` en PostgreSQL (bloqueando inmediatamente cualquier visualización o citación nueva) y se encola la purga/desactivación de sus `Chunk`, `DocumentVersion` y evidencias `[:SUPPORTED_BY]` huérfanas en Neo4j, manteniendo intactos los `Claim` que aún cuenten con respaldo de otros documentos activos.
4. **Inmutabilidad histórica de citas**: `query_citations` almacena `document_version_id`, `chunk_neo4j_id`, `page_start..page_end` y `quote_excerpt`, permitiendo auditar con qué versión exacta del contrato se respondió una pregunta histórica aunque posteriormente se cargue la versión 2.
