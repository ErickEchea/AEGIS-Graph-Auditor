# AEGIS GRAPH AUDITOR — Arquitectura Técnica Completa

> **Versión:** 1.0 (Fase 1 — Análisis y Arquitectura)  
> **Estado:** Aprobación pendiente antes de iniciar Fase 2 (Infraestructura)

---

## 1. Auditoría del Entorno Local y Validación de Compatibilidad

Antes de definir decisiones de infraestructura y dependencias, se inspeccionó el espacio de trabajo (`c:\Users\erick\Desktop\NEXORA`) y el toolchain local del equipo host (Windows / PowerShell).

### 1.1 Estado del Repositorio
- **Workspace:** `c:\Users\erick\Desktop\NEXORA` se encontraba vacío (proyecto greenfield; sin código previo que migrar o preservar).
- Se creó el esqueleto modular definitivo de 55 directorios separado por dominios y responsabilidades.

### 1.2 Matriz de Herramientas Detectadas vs. Entorno Objetivo

| Componente | Detectado en Host (Windows) | Entorno Contenerizado (Docker) | Evaluación y Decisión Técnica |
| :--- | :--- | :--- | :--- |
| **Python** | `3.11.7` (`py -0p` sin 3.12 instalado) | `python:3.12-slim` | Se fija `requires-python = ">=3.11,<3.13"` para asegurar ejecución nativa de pruebas locales en Python 3.11.7 y despliegue objetivo en Python 3.12 dentro de Docker (ADR-001). |
| **Node.js / npm** | `Node v24.13.1`, `npm 11.8.0` (`pnpm` no instalado) | `node:22-alpine` (LTS) | Se utiliza `npm` con `package-lock.json` para portabilidad inmediata sin instalar gestores adicionales (ADR-002). |
| **Docker** | `Docker 29.9.3` instalado | Docker Compose v2 | Disponibilidad del daemon Docker Desktop y plugin `docker compose` se validará en Fase 2 al levantar los servicios. |
| **Ollama** | Cliente `v0.24.0` instalado (servicio detenido) | Perfil opcional `--profile ollama` | Soporte dual: conexión al Ollama del host (`host.docker.internal:11434` para aprovechar GPU local en Windows) o servicio Docker aislado con volumen persistente `ollama_models` (ADR-003). |
| **Tesseract OCR** | No instalado en PATH local | `tesseract-ocr` + packs `spa`/`eng` en worker | OCR local operativo por defecto en Docker; en ejecución local sin Tesseract, el pipeline detecta su ausencia vía `shutil.which("tesseract")` y marca páginas escaneadas con estado `PARTIAL` en lugar de simular éxito (ADR-004). |
| **Git** | `2.53.0.windows.1` | N/A | Listo para inicialización y control de versiones con `.gitignore` estricto en Fase 2. |

### 1.3 Verificación contra Documentación Oficial Vigente
1. **`neo4j-graphrag[ollama]`**: Sustituto oficial activo del paquete obsoleto `neo4j-genai`. Incluye `OllamaLLM`, `OllamaEmbeddings`, `HybridCypherRetriever` y depende directamente del driver oficial `neo4j`. Compatible con Python 3.11–3.12 y Neo4j `>= 5.18.1`.
2. **Neo4j 5.26 Community Edition (`neo4j:5.26-community`)**:
   - **Soportado en CE:** Constraints `IS UNIQUE` (simples y compuestos), índices Range, índices **Vectoriales (Lucene HNSW)** e índices **Full-Text (Lucene)**.
   - **Solo Enterprise (NO usar en scripts DDL):** `IS NODE KEY`, `IS NOT NULL` (Property Existence) y `IS :: TYPE` (Property Type). Toda validación de obligatoriedad y tipado se aplica estrictamente en la capa de dominio Pydantic antes de persistir en Neo4j (ADR-005).
3. **Hashing de contraseñas en FastAPI**: `passlib` está abandonado y presenta conflictos con Python 3.12 y `bcrypt >= 5`. Se adopta **`pwdlib[argon2]`** (Argon2id vía `argon2-cffi`), estándar vigente recomendado por la documentación oficial de FastAPI (ADR-006).
4. **Ollama Structured Outputs**: Ollama soporta decodificación restringida por JSON Schema (`format=PydanticModel.model_json_schema()`), eliminando fallos sintácticos al extraer entidades, afirmaciones (`Claim`) e intenciones de consulta (ADR-007).
5. **Frontend moderno**: React 19 + Vite 6 + TypeScript 5 + Tailwind CSS v4 (`@tailwindcss/vite`) + `shadcn/ui` CLI oficial + Cytoscape.js + Recharts.

---

## 2. Arquitectura Técnica General

AEGIS GRAPH AUDITOR adopta una **arquitectura modular en capas orientada a eventos asíncronos**, separando estrictamente:
1. **Plano de Control y Transacciones (PostgreSQL 16):** Identidad, RBAC, sesiones, organizaciones, espacios de trabajo, proyectos, catálogo documental versionado, estado de jobs, cola de resolución de entidades, historial de consultas/citas, hallazgos de auditoría, informes y logs de auditoría.
2. **Plano de Conocimiento y Recuperación Híbrida (Neo4j 5.26 CE):** Fragmentos (`Chunk`) con vectores HNSW e índice léxico Full-Text, entidades canónicas (`Entity`), afirmaciones reificadas (`Claim`) y procedencia verificable (`[:SUPPORTED_BY]`).
3. **Plano de Procesamiento Asíncrono (Redis 7 + Celery):** Pipeline documental de 10 fases recuperable mediante checkpoints, generación de informes PDF pesados y escaneos de auditoría programables.
4. **Plano de Inferencia Local Desacoplado (Ollama + Puertos/Adaptadores):** Interfaces abstractas `LLMPort` y `EmbeddingPort` con implementación predeterminada para Ollama, permitiendo añadir proveedores futuros (vLLM, llama.cpp, OpenAI-compatible, Anthropic, Vertex) sin tocar el núcleo.
5. **Almacenamiento Documental Aislado (`storage/`):** Archivos originales guardados fuera del webroot con nombres aleatorios UUIDv4, validación por firma binaria (magic bytes), límites de tamaño y protección contra ZIP bombs y path traversal.

---

## 3. Diagrama de Componentes

```mermaid
flowchart TB
    subgraph Client["Capa de Presentación (Browser / Responsive SaaS)"]
        UI["React 19 + TypeScript + Tailwind v4 + shadcn/ui"]
        GraphViz["Explorador Interactivo (Cytoscape.js)"]
        DocViewer["Visor Documental con Resaltado por Página"]
        State["TanStack Query + Zustand + React Hook Form + Zod"]
        UI --- GraphViz
        UI --- DocViewer
        UI --- State
    end

    subgraph Edge["Gateway / Reverse Proxy (Docker Network)"]
        Nginx["Nginx / Static Frontend + Reverse Proxy /api/v1 & SSE"]
    end

    subgraph Backend["Backend Core (FastAPI — Python 3.12)"]
        MW["Security Middleware (JWT, CSRF, Rate Limit, Correlation-ID, Audit)"]
        Routers["API v1 Routers (/auth, /documents, /graphrag, /graph, /findings, /reports...)"]
        Services["Domain Services (Auth, Docs, Graph, GraphRAG, Auditing, Reports)"]
        Repos["Repositories (SQLAlchemy 2 Async + Neo4j Parameterized Cypher)"]
        Adapters["AI Ports & Adapters (LLMPort, EmbeddingPort, AntivirusPort)"]
        MW --> Routers --> Services
        Services --> Repos
        Services --> Adapters
    end

    subgraph AsyncPlane["Plano Asíncrono (Celery Workers)"]
        WorkerIngest["Celery Worker: Ingestion Queue (10-Stage Pipeline)"]
        WorkerAudit["Celery Worker: Audit & PDF Reports Queue"]
        Pipeline["Extractors (PyMuPDF/DOCX/OCR) -> Chunking -> Embed -> NER/RE -> Entity Resolution -> Graph Builder -> Validator"]
        WorkerIngest --> Pipeline
    end

    subgraph DataStores["Persistencia y Motores Locales"]
        PG[("PostgreSQL 16\n(Transaccional, RBAC, Versiones, Citas, Auditoría)")]
        Neo[("Neo4j 5.26 CE\n(Knowledge Graph + HNSW Vector + Lucene Full-Text)")]
        Redis[("Redis 7\n(Broker Celery, Rate Limit, Cache Seguro, Pub/Sub SSE)")]
        FS[("Storage Volumen Aislado\n(Documentos Originales + Informes PDF)")]
        Ollama["Ollama Local Engine\n(LLM: qwen2.5:7b / Embed: bge-m3)"]
    end

    Client -->|HTTPS / REST / SSE| Edge
    Edge -->|/api/v1/*| MW
    Repos --> PG
    Repos --> Neo
    Services --> Redis
    Services --> FS
    Adapters -->|HTTP Local| Ollama
    Redis -->|Tasks| WorkerIngest
    Redis -->|Tasks| WorkerAudit
    WorkerIngest --> PG
    WorkerIngest --> Neo
    WorkerIngest --> FS
    WorkerIngest --> Ollama
    WorkerAudit --> PG
    WorkerAudit --> Neo
    WorkerAudit --> FS
    WorkerAudit --> Ollama
```

---

## 4. Arquitectura de Seguridad y Aislamiento Multi-Tenant

El aislamiento entre organizaciones y espacios de trabajo es un invariante arquitectónico en todas las capas:

| Capa | Mecanismo de Protección |
| :--- | :--- |
| **Autenticación** | Argon2id (`pwdlib[argon2]`), JWT de acceso de corta duración (15 min) en memoria o cookie segura, Refresh Tokens opacos rotativos con `token_family_id` en cookie `HttpOnly; SameSite=Lax; Secure` (configurable para HTTP local dev), revocación automática de toda la familia ante detección de reuso. |
| **CSRF y Fuerza Bruta** | Doble envío CSRF (`X-CSRF-Token` validado contra hash de sesión) para rutas con cookie; bloqueo progresivo por cuenta + rate limiting distribuido en Redis por IP y usuario. |
| **Autorización RBAC** | Dependencias FastAPI explícitas `require_workspace_role(min_role)` validando pertenencia en `workspace_members` y rol (`admin` > `analyst` > `viewer`). Todos los endpoints de proyecto, documento, grafo, consulta e informe resuelven y verifican `workspace_id` en servidor (nunca confiando en IDs del cliente). |
| **Aislamiento en Neo4j** | Todo nodo (`Project`, `Document`, `DocumentVersion`, `Chunk`, `Entity`, `Claim`) lleva propiedad `workspace_id`. Ninguna consulta Cypher se ejecuta sin parámetro `$workspace_id` y `$allowed_project_ids`. Se implementa fallback de similitud coseno exacta dentro del workspace cuando el índice HNSW global devuelve menos de `top_k` candidatos para un workspace pequeño. |
| **Zero Cypher Injection** | Prohibido concatenar texto de usuario o salida del LLM en Cypher. Toda consulta del grafo usa un catálogo cerrado de plantillas Cypher parametrizadas (`$workspace_id`, `$entity_ids`, `$max_hops`). |
| **Anti Prompt Injection Documental** | Contenido documental encapsulado siempre bajo delimitadores `<UNTRUSTED_DOCUMENT_DATA>` con instrucción de sistema de menor privilegio; el LLM solo extrae JSON tipado o cita identificadores `[E1]..[En]`, sin capacidad de invocar herramientas ni consultas directas a BD. |
| **Seguridad Documental** | Validación triple: extensión permitida + inspección de magic bytes binarios (`%PDF-`, cabecera ZIP + estructura OOXML `[Content_Types].xml` + `word/document.xml`, UTF-8 válido para TXT/MD) + límites de tamaño y relación de compresión anti-ZIP-bomb (máx. ratio 100:1 y tamaño descomprimido máximo). Almacenamiento con clave aleatoria UUID fuera del directorio público. Puerto opcional `AntivirusPort` (ClamAV/Noop). |

---

## 5. Estructura Definitiva del Repositorio

```text
c:\Users\erick\Desktop\NEXORA\
├── frontend/
│   └── src/
│       ├── app/                  # Router, providers (QueryClient, Theme, Auth)
│       ├── components/
│       │   ├── ui/               # Primitivas shadcn/ui (Button, Table, Dialog, Sheet...)
│       │   └── shared/           # Componentes transversales (StatusBadge, CitationDrawer, DocViewerModal)
│       ├── features/
│       │   ├── auth/             # Login, registro, recuperación, guards RBAC
│       │   ├── dashboard/        # KPIs reales, gráficos crecimiento/entidades/actividad
│       │   ├── projects/         # Gestión de proyectos y miembros
│       │   ├── documents/        # Carga drag&drop, cola SSE, versiones, vista previa
│       │   ├── graph/            # Explorador Cytoscape.js, filtros, inspector lateral
│       │   ├── intelligence/     # Asistente GraphRAG 3 paneles (chat + subgrafo + evidencias)
│       │   ├── entities/         # Catálogo de entidades, alias y revisión de fusiones
│       │   ├── findings/         # Inconsistencias, relaciones ocultas y línea temporal
│       │   ├── comparator/       # Comparador de cláusulas entre documentos
│       │   ├── analytics/        # Métricas de grafo, corpus y calidad de recuperación
│       │   ├── reports/          # Generador y descarga de informes PDF
│       │   └── administration/   # Usuarios, workspaces, modelos Ollama, auditoría
│       ├── hooks/                # Hooks SSE, debounce, permisos, tema
│       ├── layouts/              # AppShell responsive + Sidebar por secciones/permisos
│       ├── services/             # Clientes HTTP tipados por dominio
│       ├── stores/               # Estado global mínimo (Zustand: sesión, workspace activo, UI)
│       ├── types/                # Contratos TypeScript espejados de OpenAPI/Pydantic
│       └── utils/                # Formateadores, validación Zod, utilidades de grafo
│
├── backend/
│   ├── app/
│   │   ├── api/v1/
│   │   │   ├── dependencies/     # Auth, RBAC, DB session, Neo4j session, Pagination
│   │   │   └── routers/          # Routers delgados (/auth, /projects, /documents, /graphrag...)
│   │   ├── core/                 # Settings (pydantic-settings), logging JSON, correlation-id, exceptions
│   │   ├── models/               # Modelos ORM SQLAlchemy 2.0
│   │   ├── schemas/              # Contratos Pydantic v2 (requests, responses, domain DTOs)
│   │   ├── repositories/         # Acceso a datos PostgreSQL y plantillas Cypher Neo4j
│   │   ├── services/             # Orquestación de lógica de negocio
│   │   ├── workers/
│   │   │   └── tasks/            # Tareas Celery (ingesta, auditoría, reportes)
│   │   ├── security/             # Argon2id, JWT, CSRF, file magic/zip-bomb validator, rate limit
│   │   ├── integrations/
│   │   │   ├── neo4j/            # Driver lifecycle, schema bootstrap, vector/fulltext index manager
│   │   │   ├── ollama/           # Cliente HTTP/SDK Ollama con retry y schema enforcement
│   │   │   ├── llm/              # LLMPort + OllamaLLMAdapter (extensible)
│   │   │   ├── embeddings/       # EmbeddingPort + OllamaEmbeddingAdapter (con prefijos/versionado)
│   │   │   └── antivirus/        # AntivirusPort + ClamAVAdapter / DisabledAdapter
│   │   ├── graph/                # Subgraph builder, Entity Resolution engine, Cypher catalog
│   │   ├── graphrag/             # Query Understanding, Hybrid Retriever (RRF), Grounder, Citation Verifier
│   │   ├── ingestion/
│   │   │   └── extractors/       # PDF (PyMuPDF+OCR), DOCX, TXT, MD + limpiador + chunker + NER/RE
│   │   ├── auditing/             # Clause comparator, inconsistency detector, hidden links, timeline
│   │   ├── reports/              # Generador de informes PDF (ReportLab)
│   │   └── main.py               # Entrypoint FastAPI + lifespan
│   ├── migrations/               # Alembic migrations
│   └── tests/
│       ├── unit/                 # Pruebas unitarias aisladas
│       ├── integration/          # PostgreSQL, Neo4j, Redis, Celery, Ollama
│       ├── security/             # Aislamiento multi-tenant, IDOR, XSS, prompt/Cypher injection
│       └── graphrag_eval/        # Corpus sintético con ground truth (recall, precisión, fidelidad citas)
│
├── infrastructure/
│   ├── docker/                   # Dockerfiles (backend, worker, frontend)
│   ├── neo4j/                    # Scripts de inicialización de constraints e índices CE
│   ├── postgres/                 # Scripts de inicialización DB
│   └── scripts/                  # Seed controlado, init Ollama, health probes
├── storage/                      # Volumen persistente aislado (documents/, reports/, temp/)
├── docs/                         # Documentación técnica completa
└── tests/
    ├── e2e/                      # Suite Playwright E2E
    └── fixtures/sample_docs/     # Documentos de prueba sintéticos etiquetados
```

---

## 6. Dependencias y Justificación Técnica

### 6.1 Backend (Python `>=3.11,<3.13` / Docker `3.12-slim`)

| Paquete | Versión Objetivo | Justificación |
| :--- | :--- | :--- |
| `fastapi` | `>=0.115,<1.0` | Framework ASGI de alto rendimiento con validación automática y OpenAPI 3.1. |
| `uvicorn[standard]` | `>=0.32` | Servidor ASGI productivo con `uvloop`/`httptools` y soporte SSE/WebSocket. |
| `pydantic` & `pydantic-settings` | `>=2.10` | Validación estricta de contratos API, JSON Schemas para Ollama y configuración tipada. |
| `sqlalchemy[asyncio]` + `asyncpg` + `psycopg[binary]` | `>=2.0.36` | ORM v2 asíncrono para FastAPI (`asyncpg`) y síncrono limpio para workers Celery (`psycopg`). |
| `alembic` | `>=1.14` | Migraciones versionadas y reproducibles de PostgreSQL. |
| `neo4j` | `>=5.26` | Driver oficial Neo4j para consultas Cypher parametrizadas e índices HNSW/Full-Text. |
| `neo4j-graphrag[ollama]` | `>=1.6` | Biblioteca oficial vigente (reemplazo de `neo4j-genai`); aporta primitivas `OllamaLLM`, `OllamaEmbeddings` y compatibilidad de retrievers. |
| `ollama` + `httpx` | `>=0.4` / `>=0.28` | Cliente Ollama con soporte nativo de `format=<json_schema>` y HTTP asíncrono con timeouts/reintentos. |
| `celery[redis]` + `redis` | `>=5.4` / `>=5.2` | Cola distribuida para ingesta de 10 fases, rate limiting y Pub/Sub para progreso SSE. |
| `pymupdf` (`fitz`) | `>=1.25` | Extracción precisa de PDF por página, bloques, encabezados, tablas y coordenadas (`bbox`). |
| `python-docx` | `>=1.1.2` | Extracción estructural de DOCX (párrafos, estilos de encabezado, tablas). |
| `pytesseract` + `pillow` | `>=0.3.13` / `>=11.0` | OCR local opcional sobre páginas escaneadas renderizadas con PyMuPDF. |
| `pwdlib[argon2]` | `>=0.2.1` | Hashing Argon2id recomendado por FastAPI (evita `passlib` obsoleto). |
| `pyjwt` + `cryptography` | `>=2.10` | Generación y verificación robusta de JWT con rotación de claves. |
| `python-multipart` | `>=0.0.20` | Streaming de carga múltiple `multipart/form-data`. |
| `rapidfuzz` | `>=3.10` | Similitud léxica de alto rendimiento (Jaro-Winkler / token sort) para Entity Resolution y verificación de citas. |
| `reportlab` | `>=4.2` | Generación determinista de informes PDF sin dependencias nativas frágiles (Cairo/Pango) en Windows/Linux. |
| `structlog` | `>=24.4` | Logs estructurados JSON con Correlation IDs y redacción automática de secretos. |
| `tenacity` | `>=9.0` | Reintentos con backoff exponencial en llamadas a Ollama y Neo4j. |
| `pytest`, `pytest-asyncio`, `httpx`, `ruff` | Últimas estables | Suite de pruebas unitarias, integración, seguridad, calidad GraphRAG y linting estático. |

### 6.2 Frontend (Node 22 LTS / npm)

| Paquete | Justificación |
| :--- | :--- |
| `react` + `react-dom` (19) + `typescript` (5.7+) | Base tipada estricta para aplicación SaaS empresarial. |
| `vite` (6) + `@tailwindcss/vite` + `tailwindcss` (4) | Build ultrarrápido y sistema de diseño CSS-first con modo claro/oscuro. |
| `shadcn/ui` (`@radix-ui/*`, `class-variance-authority`, `clsx`, `tailwind-merge`) | Componentes accesibles, limpios y completamente personalizables sin lock-in visual. |
| `lucide-react` | Iconografía consistente y minimalista. |
| `react-router-dom` (v7) | Enrutamiento declarativo con layouts protegidos y guards por rol. |
| `@tanstack/react-query` (v5) | Cache, invalidación, estados loading/error/retry y sincronización con API REST. |
| `zustand` (v5) | Estado global liviano (sesión, workspace activo, preferencias de tema y panel inspector). |
| `cytoscape` + `cytoscape-fcose` | Motor de grafos interactivo profesional con layout force-directed estable, filtros incrementales y exportación PNG/JSON. |
| `recharts` | Gráficos declarativos para Dashboard y Analítica conectados a métricas reales. |
| `react-hook-form` + `zod` + `@hookform/resolvers` | Formularios tipados y validación síncrona consistente con contratos del backend. |
| `pdfjs-dist` | Renderizado real de PDFs en navegador con salto a página exacta y resaltado de evidencia. |
| `@playwright/test` | Pruebas E2E automatizadas del flujo completo de usuario. |

---

## 7. Plan de Implementación por Módulos (9 Fases Verificables)

Cada fase finaliza con verificación real y aprobación explícita antes de iniciar la siguiente:

| Fase | Alcance y Módulos | Criterio de Verificación ("Done") |
| :--- | :--- | :--- |
| **Fase 1 (Actual)** | Análisis de entorno, arquitectura, modelos PostgreSQL & Neo4j, pipeline GraphRAG, ADRs y esqueleto de carpetas. | Revisión y aprobación de arquitectura por el usuario. |
| **Fase 2 — Infraestructura** | `docker-compose.yml`, `.env.example`, `.gitignore`, Dockerfiles, scripts init PostgreSQL/Neo4j/Ollama, verificación de volúmenes y redes. | Contenedores levantados y saludables; constraints/índices Neo4j CE creados; conectividad verificada entre PostgreSQL, Neo4j, Redis y Ollama. |
| **Fase 3 — Backend Core** | SQLAlchemy 2 + Alembic, Auth Argon2id/JWT/Refresh Rotation/CSRF/Rate Limit, RBAC multi-workspace, CRUD Proyectos y Documentos (carga segura + magic bytes + SHA-256 + duplicados + versiones + vista previa), Health/Readiness, Audit Logs. | Migraciones aplicadas; pruebas unitarias e integración de Auth, RBAC, aislamiento multi-tenant y carga documental en verde. |
| **Fase 4 — Pipeline Documental** | Celery + Redis, 10 estados con checkpoints e idempotencia, extractores PDF/DOCX/TXT/MD + OCR opcional, limpieza, chunking semántico-estructural, embeddings por lotes versionados, NER/RE estructurado anti-injection, Entity Resolution (determinista + cola manual), Graph Builder + Validator, SSE de progreso. | Ingesta real end-to-end de PDF y DOCX sintéticos verificando páginas, chunks, embeddings, entidades, claims y evidencias en Neo4j y PostgreSQL. |
| **Fase 5 — Motor GraphRAG** | Query Understanding estructurado, Vector Search con fallback anti-starvation, Lucene Full-Text Search, catálogo de plantillas Cypher parametrizadas, Reciprocal Rank Fusion (RRF), Grounding Threshold, generación con Ollama, Citation Verifier y serialización de subgrafo. | Consultas multi-documento reales devolviendo respuestas fundamentadas, citas verificables por página, subgrafos reales y detección explícita de ausencia de evidencia. |
| **Fase 6 — Frontend SaaS** | AppShell minimalista (dark/light), Dashboard con métricas reales, Proyectos, Gestión Documental + visor con resaltado por página, Asistente GraphRAG 3 paneles, Explorador Cytoscape.js completo, Entidades y revisión de fusiones, Administración y estados completos (loading/empty/error/retry). | Build TypeScript limpio y todas las pantallas consumiendo endpoints reales del backend sin datos ficticios. |
| **Fase 7 — Auditoría Avanzada** | Comparador de cláusulas, Detector de inconsistencias (evidencias enfrentadas), Detector de relaciones ocultas cross-document, Análisis temporal / timeline y Generador de informes PDF (ReportLab) + vistas UI conectadas. | Detección verificada de contradicciones/cláusulas similares/relaciones ocultas sobre corpus de prueba y descarga de PDF real validado. |
| **Fase 8 — Calidad y Seguridad** | Pruebas unitarias completas, integración, seguridad (aislamiento, IDOR, archivos maliciosos, prompt/Cypher injection, documentos eliminados), evaluación de calidad GraphRAG (recall, precisión, fidelidad de citas) y E2E Playwright. | Ejecución real de todas las suites, corrección de fallos raíz y reporte de resultados verificados. |
| **Fase 9 — Entrega Final** | Documentación completa faltante (`API.md`, `SECURITY.md`, `TESTING.md`, `DEPLOYMENT.md`, `USER_GUIDE.md`, `README.md`), script de demo sintética aislada, verificación final con Docker Compose desde cero. | Arranque reproducible limpio siguiendo el `README.md` y checklist de aceptación completo. |
