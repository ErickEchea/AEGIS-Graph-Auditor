# AEGIS GRAPH AUDITOR — Pipeline Documental y Motor GraphRAG

> Este documento especifica los dos núcleos algorítmicos de AEGIS: el **Pipeline Asíncrono de Ingesta (10 Fases)** y el **Motor Híbrido GraphRAG con Verificación de Citas**.

---

## Parte I — Pipeline de Ingesta Documental (10 Fases Asíncronas en Celery)

### 1. Máquina de Estados y Diagrama de Flujo

```mermaid
flowchart TD
    Upload["Fase 1: Recepción HTTP 202\nValidación triple (ext + magic bytes + ZIP-bomb)\nSHA-256 + Duplicados + Storage aislado"]
    Upload --> Q["QUEUED\n(Job registrado en PostgreSQL + Celery task)"]
    Q --> S1["VALIDATING\nIntegridad, cuota workspace, antivirus opcional"]
    S1 --> S2["EXTRACTING\nPyMuPDF (PDF) / python-docx / TXT / MD\n+ Tesseract OCR opcional en páginas escaneadas"]
    S2 --> S3["CHUNKING\nLimpieza + Normalización preservando cifras/fechas\nFragmentación semántico-estructural con offsets"]
    S3 --> S4["EMBEDDING\nLotes hacia Ollama (bge-m3 / nomic-embed-text)\nVerificación estricta de dimensiones y digest"]
    S4 --> S5["ENTITY_EXTRACTION\nLLM JSON Schema Estricto anti-prompt-injection\nAlineación programática de quotes vs Chunk.text"]
    S5 --> S6["ENTITY_RESOLUTION\nNormalización determinista + similitud híbrida\nAuto-link sin ambigüedad / Cola manual si ambiguo"]
    S6 --> S7["GRAPH_BUILDING\nUpsert transaccional idempotente en Neo4j\nDocumentVersion -> Chunk -> Entity -> Claim -> SUPPORTED_BY"]
    S7 --> S8["INDEXING & VALIDATING\nVerificación integridad referencial, páginas,\nembeddings y aislamiento workspace_id"]
    S8 -->|0 páginas ilegibles| DONE["COMPLETED"]
    S8 -->|Páginas ilegibles o OCR parcial| PART["PARTIAL"]
    S1 & S2 & S3 & S4 & S5 & S6 & S7 & S8 -->|Error irrecuperable tras reintentos| FAIL["FAILED"]
    Q & S1 & S2 & S3 & S4 & S5 & S6 & S7 & S8 -->|Cancelación solicitada| CANC["CANCELLED"]
```

### 2. Contratos Técnicos por Fase

| Fase | Estado Celery | Responsabilidad y Garantías | Checkpoint / Recuperación |
| :--- | :--- | :--- | :--- |
| **1. Recepción** | `QUEUED` | Valida extensión, firma binaria real (`%PDF-`, ZIP+OOXML, texto UTF-8), tamaño máx. y ratio ZIP-bomb. Calcula SHA-256 y detecta duplicados en `(workspace_id, project_id)`. Persiste binario con nombre UUID fuera del webroot, crea `documents`/`document_versions`/`ingestion_jobs` y devuelve **HTTP 202** con `job_id`. | Registro persistido antes de encolar en Redis. |
| **2. Validación** | `VALIDATING` | Verifica presencia física del archivo, hash SHA-256 coincidente y ejecuta `AntivirusPort.scan()` (ClamAV opcional o modo auditado). | `checkpoint.validated = true`. |
| **3. Extracción** | `EXTRACTING` | **PDF (`PyMuPDF`)**: extrae por página bloques, encabezados por tamaño de fuente, tablas y `char_start..char_end`. Si una página tiene `< 25` chars útiles e imágenes rasterizadas, invoca Tesseract OCR local (`spa+eng`); si OCR falla o no está disponible, incrementa `unreadable_pages_count` y registra advertencia por página. **DOCX (`python-docx`)**: conserva jerarquía `Heading 1..6`, párrafos y tablas (con paginación lógica estimada/sección). **TXT/MD**: estructura por headings Markdown. | Artefacto estructurado por página guardado en `storage/temp/<job_id>/extracted.json`. |
| **4. Limpieza y Chunking** | `CHUNKING` | Corrige mojibake/caracteres de control sin alterar fechas, montos ni identificadores legales. Divide respetando límites de cláusulas/encabezados y párrafos con `chunk_size` y `chunk_overlap` configurables por workspace. Calcula `text_hash` y conserva `page_start`, `page_end`, `char_start`, `char_end`, `section_title`, `section_type`. | `storage/temp/<job_id>/chunks.json`. Reutiliza embeddings si `text_hash` + `embedding_model` ya existe en versión previa. |
| **5. Embeddings** | `EMBEDDING` | Genera vectores por lotes (`batch_size=16`) mediante `EmbeddingPort` (Ollama). Verifica que `len(vector) == configured_embedding_dim` y registra `embedding_model` + `embedding_model_version` (digest Ollama). Asegura existencia del índice vectorial dedicado en Neo4j. | Persiste vectores por lote; ante reintento reanuda desde el primer chunk sin vector. |
| **6. Extracción NER/RE** | `ENTITY_EXTRACTION` | Envía cada fragmento encapsulado en `<UNTRUSTED_DOCUMENT_CHUNK>` al `LLMPort` con JSON Schema estricto (Pydantic). Extrae entidades tipadas y afirmaciones (`Claim`) con `quote` verbatim. **Validador de citas de extracción**: verifica mediante coincidencia exacta o alineación difusa (`rapidfuzz >= 88%`) que la `quote` existe realmente en `Chunk.text` y calcula `char_start..char_end`; descarta cualquier afirmación alucinada sin soporte literal. | Guarda extracciones por `chunk_id`; reanuda desde último chunk procesado. |
| **7. Entity Resolution** | `ENTITY_RESOLUTION` | 1) Normalización determinista (trim, lowercase, diacríticos, abreviaturas legales `S.A.`, `Corp.`, `Inc.`, `Ltd.`). 2) Coincidencia exacta determinista por `(workspace_id, normalized_name, entity_type)` -> fusiona alias sin ambigüedad. 3) Candidatos cercanos (similitud coseno `name_embedding >= 0.84` o lexical `>= 0.88` sin coincidencia exacta) -> **NO fusiona automáticamente**; inserta en `entity_merge_candidates` (`status='pending'`) para confirmación humana en UI. | Lista canónica resuelta + candidatos insertados idempotentemente. |
| **8. Construcción del Grafo** | `GRAPH_BUILDING` | Ejecuta `MERGE` idempotente en Neo4j en transacciones acotadas: `Workspace -> Project -> Document -> DocumentVersion -> Chunk (NEXT_CHUNK)`, `Chunk -[:MENTIONS]-> Entity`, `Claim -[:SUBJECT|OBJECT]-> Entity`, `Claim -[:SUPPORTED_BY]-> Chunk`. Desactiva `is_current=false` en versiones anteriores del mismo documento solo tras éxito completo de la nueva versión. | Operaciones 100% idempotentes por UUID deterministas. |
| **9. Validación Integridad** | `INDEXING` | Ejecuta chequeo automatizado post-escritura: todos los `Chunk` pertenecen al `workspace_id`, tienen `embedding` válido y `page_start >= 1`; todo `Claim` tiene `SUBJECT`, `OBJECT` y al menos un `SUPPORTED_BY`; ausencia de duplicados en versión. | Reporte de validación en `ingestion_jobs.metrics_json`. |
| **10. Finalización** | `COMPLETED` / `PARTIAL` | Actualiza `documents.current_version_id`, contadores reales (`chunk_count`, `entity_count`, `claim_count`), publica evento final en Redis Pub/Sub para SSE, registra `audit_logs` y limpia temporales. Si `unreadable_pages_count > 0` o hubo chunks con fallo recuperado parcialmente, marca `PARTIAL`. | Limpieza de `storage/temp/<job_id>`. |

---

## Parte II — Motor Híbrido GraphRAG

### 3. Diagrama del Pipeline de Consulta GraphRAG

```mermaid
flowchart TB
    Q["Pregunta del Usuario + Contexto (workspace_id, project_ids)"]
    Q --> QU["A. Comprensión de Consulta\n(LLM JSON Schema + Entity Linker)\n-> Intent, Entidades, Tipo de Relación, Plantillas Cypher"]

    QU --> V["B. Recuperación Vectorial\nNeo4j HNSW (over-fetch + fallback coseno workspace)\n-> Ranked List V"]
    QU --> FT["C. Recuperación Léxica Full-Text\nNeo4j Lucene (chunks + entidades exactas)\n-> Ranked List T"]
    QU --> GR["D. Recorrido Acotado del Grafo\nPlantillas Cypher Parametrizadas (<=3 hops, <=120 nodos)\n-> Claims + Entidades + Chunks SUPPORTED_BY -> Ranked List G"]

    V & FT & GR --> RRF["E. Fusión Reciprocal Rank Fusion (RRF)\nscore(c) = w_v/(60+r_v) + w_t/(60+r_t) + w_g/(60+r_g)\n+ Umbral Mínimo de Evidencia"]

    RRF -->|Evidencia insuficiente| NOEV["Respuesta Determinista:\n'No se encontró evidencia documental suficiente\npara confirmar esta relación'"]
    RRF -->|Evidencia suficiente| CTX["F. Construcción de Contexto Verificado\nEtiquetas opacas [E1]..[En] + Claims [C1]..[Cm]\nEncapsulado <UNTRUSTED_DOCUMENT_EVIDENCE>"]

    CTX --> GEN["G. Generación Fundamentada (Ollama JSON Schema)\ndirect_answer, findings[], entities[], relationships[],\nconfidence, limitations, evidence_refs[]"]
    GEN --> VER["H. Verificador de Citas y Subgrafo (Backend)\nValida cada [Ei] contra BD, descarta citas inexistentes,\nconstruye subgrafo Cytoscape + persiste query_runs & query_citations"]
    VER --> OUT["Respuesta Verificable al Usuario\n(Texto + Hallazgos + Citas clicables por página + Subgrafo interactivo)"]
```

### 4. Fusión de Rankings (Reciprocal Rank Fusion — RRF)

Nunca se suman ni comparan directamente puntuaciones de similitud coseno (`[0, 1]`) con puntuaciones Lucene BM25 (`[0, +∞)`). En su lugar se fusionan los rangos ordinales:

$$\text{RRF}(c) = \frac{w_v}{k + r_v(c)} + \frac{w_t}{k + r_t(c)} + \frac{w_g}{k + r_g(c)}$$

Con parámetros configurables por defecto:
- $k = 60$ (estabilización clásica de Cormack et al.).
- $w_v = 1.0$ (recuperación semántica vectorial).
- $w_t = 0.9$ (coincidencia léxica exacta de cláusulas, códigos, NIFs, fechas, montos).
- $w_g = 1.2$ (evidencias que respaldan directamente un `Claim` del grafo conectado a las entidades consultadas).
- **Bono de corroboración multi-canal**: los fragmentos recuperados simultáneamente por al menos 2 canales independientes (p. ej. Vector + Grafo) suben naturalmente en RRF, reduciendo falsos positivos semánticos.

### 5. Protección Contra Alucinaciones y Verificación de Citas

1. **Umbral de Abstención (Anti-Alucinación):** Si ningún fragmento supera el umbral mínimo semántico (`cosine >= 0.32`), ni existe coincidencia léxica significativa ni afirmación del grafo vinculada, el motor **no invoca generación especulativa** y devuelve directamente:
   > *"No se encontró evidencia documental suficiente para confirmar esta relación."*
2. **Distinción Semántica vs. Jurídica:** El prompt y los contratos de salida diferencian explícitamente *similitud textual/semántica* (señal analítica) de *equivalencia contractual o prueba legal*.
3. **Verificación Determinista de Referencias (`CitationVerifier`):**
   - El LLM únicamente puede emitir etiquetas `[E1]`, `[E2]`, ... presentes en el mapa de evidencias de la sesión.
   - El backend valida que cada etiqueta exista en el mapa recuperado de Neo4j/PostgreSQL, elimina cualquier referencia inventada, adjunta los metadatos reales (`document_id`, `document_version_id`, `filename`, `page_start`, `page_end`, `char_start`, `char_end`, `uploaded_at`, `evidence_id`, `claim_id`, `quote_excerpt`) y persiste en `query_citations`.
   - Al hacer clic en una cita en la interfaz, el visor abre exactamente `document_id` (versión `document_version_id`), navega a `page_start` y resalta `quote_excerpt` mediante los offsets verificados.

### 6. Ejemplo de Resolución End-to-End (Caso Núcleo del Producto)

**Consulta:** *"¿Qué proveedores comparten cláusulas de penalización similares con el proyecto X y en qué documentos aparecen?"*

1. **Query Understanding** detecta intención `cross_document_relation` + `clause_comparison`, entidad semilla `"Proyecto X"` (`PROJECT`), conceptos objetivo `SUPPLIER` y `CLAUSE` (`penalización`).
2. **Vector Search** recupera cláusulas de penalización semánticamente afines en todo el workspace autorizado.
3. **Full-Text Search** recupera menciones exactas de `"Proyecto X"`, `"penalización"`, `"multa"`, `"cláusula penal"`.
4. **Graph Traversal** parte de `(:Entity {canonical_name: "Proyecto X"})`, recorre `(:Claim)-[:SUBJECT|OBJECT]->(:Entity {entity_type: "SUPPLIER"})` y las cláusulas vinculadas (`SUJETO_A_PENALIZACION` / `INCLUYE_CLAUSULA`), encontrando otros contratos y proveedores vinculados a cláusulas similares.
5. **RRF Fusion** consolida fragmentos y `Claim`s respaldados por `[:SUPPORTED_BY]`.
6. **Generación + Citation Verifier** produce hallazgos ordenados por relevancia, citas verificables (`Contrato_001.pdf — pág. 12`, `Contrato_004.pdf — pág. 8`), advertencia de alcance analítico y el subgrafo Cytoscape listo para inspección e interacción.
