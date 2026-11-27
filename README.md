<div align="center">

<img src="docs/assets/aegis-banner.svg" alt="AEGIS Graph Auditor — Plataforma Empresarial de Inteligencia Documental y GraphRAG" width="100%" />

<br/>

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/React-19-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.8-3178C6?style=for-the-badge&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Tailwind CSS v4](https://img.shields.io/badge/Tailwind_CSS-v4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![Neo4j 5.26 CE](https://img.shields.io/badge/Neo4j-5.26_CE-018BFF?style=for-the-badge&logo=neo4j&logoColor=white)](https://neo4j.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Ollama Local](https://img.shields.io/badge/Ollama-100%25_Local_AI-0B1220?style=for-the-badge&logo=ollama&logoColor=white)](https://ollama.com/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981?style=for-the-badge)](LICENSE)

<br/>

**Plataforma empresarial de inteligencia documental, auditoría inteligente y descubrimiento de conocimiento mediante GraphRAG Híbrido — 100% local, trazable por página exacta y diseñada contra alucinaciones.**

<p>
  <a href="#-qué-hace-aegis-graph-auditor">¿Qué hace?</a> •
  <a href="#-tour-visual-de-la-plataforma">Tour Visual</a> •
  <a href="#-arquitectura-del-sistema">Arquitectura</a> •
  <a href="#-motor-híbrido-graphrag-y-auditoría">GraphRAG &amp; Auditoría</a> •
  <a href="#-seguridad-owasp-y-privacidad-local">Seguridad OWASP</a> •
  <a href="#-calidad-verificada-y-benchmarks">Benchmarks</a> •
  <a href="#-inicio-rápido">Inicio Rápido</a> •
  <a href="#-documentación-completa">Documentación</a>
</p>

</div>

---

## 🎯 ¿Qué hace AEGIS GRAPH AUDITOR?

Los sistemas **RAG tradicionales** recuperan fragmentos de texto aislados por similitud vectorial, pero fallan cuando una pregunta exige **relacionar información dispersa entre decenas de contratos, adendas e informes técnicos**, detectar contradicciones entre versiones o demostrar exactamente de qué página salió cada afirmación.

**AEGIS GRAPH AUDITOR** resuelve este problema construyendo automáticamente un **Grafo de Conocimiento verificable en Neo4j** conectado a índices vectoriales y full-text, combinando recuperación híbrida (**Vector + Léxica + Multi-Salto en Grafo + RRF**) con verificación estricta de evidencias y ejecución **100% local mediante Ollama** (sin APIs comerciales ni fuga de documentos).

### RAG Tradicional vs. AEGIS GraphRAG

| Capacidad | RAG Tradicional | AEGIS GRAPH AUDITOR |
| :--- | :---: | :--- |
| Recuperación semántica + léxica + multi-salto | ❌ Solo top-K vectorial | ✅ **Híbrido (HNSW + Lucene + Neo4j 1–3 hops + RRF `k=60`)** |
| Conexión de entidades a través de múltiples documentos | ❌ Fragmentos aislados | ✅ **Grafo reificado (`:Entity` ← `:Claim` → `:Entity` + `[:SUPPORTED_BY]`)** |
| Resolución de duplicados corporativos | ❌ Nombres repetidos | ✅ **Matching determinista + cola humana auditable `[:MERGED_INTO]`** |
| Protección contra alucinaciones | ⚠️ Dependiente del prompt | ✅ **Verificador de citas en backend + abstención determinista** |
| Trazabilidad exacta al documento original | ⚠️ Referencias genéricas | ✅ **Visor documental PDF/texto con salto a página y cita resaltada** |
| Auditoría proactiva (contradicciones, cláusulas, timeline) | ❌ No incluida | ✅ **Comparador, inconsistencias, relaciones ocultas, línea temporal y PDF** |
| Privacidad y aislamiento multi-tenant | ⚠️ Variable | ✅ **100% local con Ollama + aislamiento PostgreSQL/Neo4j por workspace** |

### 💡 Ejemplo real de funcionamiento

Un equipo carga contratos, adendas e informes técnicos en un proyecto y pregunta:

> **«¿Qué proveedores comparten cláusulas de penalización similares con el Proyecto X y en qué documentos aparecen?»**

En segundos, AEGIS:
1. **Analiza la intención y entidades** de la pregunta (`Proyecto X`, penalizaciones, proveedores).
2. **Recupera en paralelo** fragmentos vectoriales (`bge-m3` 1024d), coincidencias léxicas (Lucene) y relaciones multi-salto `:Claim` en Neo4j.
3. **Fusiona y filtra evidencias** mediante **Reciprocal Rank Fusion (RRF)** verificando que cada documento siga activo en PostgreSQL.
4. **Genera una respuesta fundamentada** con etiquetas clicables `[E1]`, `[E2]`, nivel de confianza y aviso de limitaciones analíticas.
5. **Dibuja el subgrafo interactivo** con **Cytoscape.js** y permite **abrir cada contrato en la página exacta** con la cita resaltada.

---

## 🖼️ Tour Visual de la Plataforma

> *Capturas reales de la aplicación ejecutándose localmente sobre Docker Compose + Neo4j 5.26 CE + Ollama (`llama3.1:8b` + `bge-m3`).*

### 1. Panel de Inteligencia Documental (Dashboard Ejecutivo)
Métricas en tiempo real del espacio de trabajo (documentos procesados, entidades activas en Neo4j, relaciones verificadas `:Claim`, consultas GraphRAG), gráficos Recharts, estado en vivo de **Neo4j / Ollama** y bitácora de auditoría.

<img src="docs/assets/screenshots/01-dashboard.png" alt="Dashboard Ejecutivo de AEGIS Graph Auditor" width="100%" />

---

### 2. Asistente Inteligente GraphRAG (Espacio de 3 Paneles)
Núcleo del producto: **conversación fundamentada con etiquetas `[E1]` clicables** (izquierda), **subgrafo interactivo Cytoscape.js** de la consulta (centro) y **panel de evidencias verificadas** con botón directo *Abrir pág. X* al visor documental con resaltado automático (derecha).

<img src="docs/assets/screenshots/02-graphrag-assistant.png" alt="Asistente GraphRAG de 3 Paneles con Subgrafo y Evidencias" width="100%" />

---

### 3. Explorador Interactivo de Grafos de Conocimiento (`Cytoscape.js`)
Navegación visual sobre el grafo en Neo4j con layout orgánico `fCoSE`, filtros por proyecto, documento, tipo de entidad y predicado, **buscador de ruta más corta** entre entidades, expansión incremental (`+1 salto`), inspector lateral con citas exactas y exportación a **PNG / JSON**.

<img src="docs/assets/screenshots/03-graph-explorer.png" alt="Explorador de Grafos de Conocimiento en Cytoscape.js" width="100%" />

---

### 4. Auditoría Inteligente — Hallazgos, Inconsistencias y Línea Temporal
Detección automatizada de **inconsistencias económicas, porcentuales y de vigencias** entre documentos distintos (vinculando siempre `>= 2` evidencias contrapuestas), **relaciones ocultas multi-documento**, flujo de triaje (`Confirmar` / `Descartar`) y **línea temporal cronológica**.

<img src="docs/assets/screenshots/04-findings-auditing.png" alt="Hallazgos de Auditoría e Inconsistencias Contrapuestas" width="100%" />

---

### 5. Comparador Documental y de Cláusulas
Emparejamiento semántico + léxico de cláusulas entre dos documentos mostrando **similitud combinada**, señales compartidas (*penalización, obligación, plazo, fuerza mayor*) y **diferencias textuales/cuantitativas deterministas** (`5%` vs `10%`, `5 días hábiles` vs `10 días hábiles`, montos y fechas), siempre enmarcado como señal analítica y no equivalencia jurídica.

<img src="docs/assets/screenshots/05-clause-comparator.png" alt="Comparador Documental y de Cláusulas" width="100%" />

---

## 🏗️ Arquitectura del Sistema

```mermaid
flowchart LR
    UI["Frontend SaaS\nReact 19 • TypeScript • Tailwind v4\nCytoscape.js • Recharts • PDF.js"] -->|Nginx Proxy /api/v1 & SSE| API["Backend FastAPI\nAuth Argon2/JWT/CSRF • RBAC\nHybrid GraphRAG • Smart Auditing"]

    API --> PG[("PostgreSQL 16\nUsuarios, RBAC, Proyectos\nDocumentos, Versiones, Citas\nHallazgos, Informes, Auditoría")]
    API --> NEO[("Neo4j 5.26 CE\n:Entity, :Claim, :Chunk\nÍndices HNSW + Full-Text Lucene")]
    API --> RED[("Redis 7.4\nCelery Broker • Rate Limit\nSSE Pub/Sub en Vivo")]

    RED --> WRK["Celery Async Worker\nIngesta 10 Fases + Tesseract OCR\nInformes PDF ReportLab"]
    WRK --> PG
    WRK --> NEO
    WRK --> STG[("Storage Aislado\nDocumentos & PDFs\nSin acceso desde Nginx")]

    API --> OLL["Ollama Local\nLLM (llama3.1:8b)\nEmbeddings (bge-m3 1024d)"]
    WRK --> OLL
```

### Diseño de Datos Dual (Sin tercera base vectorial innecesaria)
- **PostgreSQL 16 (20 tablas normalizadas + Alembic)**: identidad, organizaciones, workspaces, RBAC, proyectos, documentos, historial de versiones con SHA-256, cola de ingesta, historial de consultas, citas verificadas, hallazgos de auditoría, informes PDF y `audit_logs`.
- **Neo4j 5.26 Community Edition**: almacena nodos `:Workspace`, `:Project`, `:Document`, `:Chunk` (con embeddings versionados por modelo/dimensión), `:Entity` y afirmaciones reificadas `:Claim` vinculadas mediante `[:SUPPORTED_BY]` con cita textual exacta, offsets y número de página.

---

## 🧠 Motor Híbrido GraphRAG y Auditoría

### Pipeline Asíncrono de Ingesta en 10 Fases (`Celery` + `SSE`)
```text
[1. Validación binaria & anti-ZIP-bomb] → [2. Extracción PyMuPDF + Tesseract OCR / DOCX] →
[3. Limpieza preservando montos/fechas] → [4. Chunking estructural por cláusula/página] →
[5. Embeddings versionados (bge-m3)]    → [6. Extracción NER/RE con alineación de citas] →
[7. Resolución de entidades + cola ER]  → [8. Escritura idempotente en Neo4j (:Claim)]  →
[9. Validación de integridad del grafo] → [10. Progreso en vivo vía SSE (Redis Pub/Sub)]
```

### Recuperación Híbrida GraphRAG y Control Anti-Alucinaciones
1. **Comprensión estructurada** de intención (`clause_comparison`, `inconsistency_check`, `cross_document_relation`, `timeline_analysis`, `multi_hop_discovery`, `entity_profile`, `fact_lookup`).
2. **Búsqueda vectorial HNSW + fallback exacto multi-tenant** con conversión explícita de `(1 + cos)/2` de Neo4j a similitud coseno real `[-1, 1]` (ADR-014).
3. **Búsqueda léxica Full-Text Lucene** sanitizada contra inyección de operadores.
4. **Recorrido acotado del grafo** (`1-hop`, `2-hop` cruzando documentos y `shortestPath`) usando exclusivamente plantillas Cypher parametrizadas.
5. **Fusión ponderada Reciprocal Rank Fusion (`RRF, k=60`)** sin sumar escalas crudas incompatibles.
6. **Verificador de citas en backend (`citation_verifier.py`)**: contrasta cada `[En]` contra PostgreSQL activo, descarta referencias inventadas y aplica abstención determinista (*«No se encontró evidencia documental suficiente para confirmar esta relación.»*) cuando falta soporte.

### Módulos de Auditoría Inteligente e Informes PDF
- **Comparador de Cláusulas** (`POST /api/v1/findings/compare-clauses`): similitud semántica + léxica + diferencias textuales/cuantitativas.
- **Detector de Inconsistencias** (`POST /api/v1/findings/detect-inconsistencies`): montos, porcentajes, plazos SLA y fechas contradictorias entre documentos.
- **Detector de Relaciones Ocultas** (`POST /api/v1/findings/detect-hidden-relationships`): conexiones indirectas vía entidades puente en Neo4j.
- **Analizador Temporal** (`GET /api/v1/findings/timeline`): cronología ISO unificada + detección de vigencias invertidas.
- **Informes PDF Ejecutivos** (`POST /api/v1/reports` → Celery `queue=reports` → **ReportLab**): resumen ejecutivo, documentos con SHA-256, entidades, relaciones, hallazgos, línea temporal, apéndice de citas verificables y aviso de limitaciones y no equivalencia jurídica.

---

## 🛡️ Seguridad OWASP y Privacidad Local

| Control de Seguridad | Implementación Verificada |
| :--- | :--- |
| **Autenticación y Sesiones** | Hashing **Argon2id** (`pwdlib`), JWT de 15 min en memoria, refresh tokens en cookie `HttpOnly` con **rotación y revocación de familia** ante reuso. |
| **CSRF & Fuerza Bruta** | Protección **Double-Submit CSRF** (`X-CSRF-Token`) + rate limiting por IP en Redis + bloqueo temporal tras 5 intentos fallidos. |
| **Aislamiento Multi-Tenant** | Verificación estricta de `workspace_id` y `organization_id` en PostgreSQL y Neo4j; accesos cruzados bloqueados con `404` (anti-IDOR). |
| **Validación Documental** | Verificación de **magic bytes** (PDF/DOCX/TXT/MD), bloqueo de ejecutables renombrados y **ZIP Bombs** (`ratio > 100x`), sanitización anti path traversal y volumen `storage/` aislado de Nginx. |
| **Anti-Inyección (SQL / Cypher / Lucene)** | ORM SQLAlchemy 2 parametrizado, catálogo Cypher estático sin concatenación ni Text2Cypher por LLM, y sanitizador Lucene. |
| **Defensa contra Prompt Injection (OWASP LLM01)** | Delimitadores `<UNTRUSTED_DOCUMENT_CHUNK>` / `<UNTRUSTED_DOCUMENT_EVIDENCE>` + alineación programática de citas + verificador de citas en backend. |
| **Purga Post-Eliminación** | `DELETE /documents/{id}` bloquea descargas/vistas (`404`) y purga inmediatamente `:Chunk`, `[:SUPPORTED_BY]` y `:Claim` huérfanos en Neo4j. |

---

## 📊 Calidad Verificada y Benchmarks

Todas las pruebas se ejecutan contra el stack real (PostgreSQL + Neo4j + Redis + Celery + Nginx + Ollama local), sin mocks en los flujos principales:

| Suite de Verificación | Resultado | Detalle Clave |
| :--- | :---: | :--- |
| **Linting & Typecheck** (`ruff` + `tsc -b` + `vite build`) | ✅ **0 errores** | Backend Python 3.12 limpio y bundle SPA empaquetado con `pdf.worker` local. |
| **Pruebas Unitarias** (`backend/tests/unit/`) | ✅ **19 / 19 PASSED** | Seguridad, extractores, chunking, ER, RRF, verificador de citas, auditoría y PDF. |
| **Integración E2E por Fases** (`backend/tests/integration/`) | ✅ **100% PASSED** | Auth/RBAC, Ingesta SSE + Merge, GraphRAG multi-doc, Auditoría + PDF Celery. |
| **Suite de Seguridad OWASP** (`backend/tests/security/`) | ✅ **2 / 2 PASSED** | `401`, RBAC `403`, IDOR `404` (12 rutas), ZIP bomb `422`, **Prompt Injection en PDF neutralizada**, purga verificada. |
| **Evaluación Cuantitativa GraphRAG** (`backend/tests/graphrag_eval/`) | ✅ **1 / 1 PASSED** | **Retrieval Recall: `1.00`** • **Relation Verifiability: `1.00`** (`12/12`) • **Citation Fidelity: `1.00`** • **Cross-Doc: `1.00`** • **Abstention: `1.00`**. |
| **Playwright E2E en Chromium** (`tests/e2e/aegis.e2e.spec.ts`) | ✅ **1 / 1 PASSED** | Flujo completo UI: Registro → Proyecto → Carga → Grafo → GraphRAG → Visor → Hallazgos → Descarga `%PDF-` → Logout (`0 pageerror`). |

---

## 🚀 Inicio Rápido

### Prerrequisitos
- **Docker Engine 24+** y **Docker Compose v2**
- **Ollama** instalado localmente (o usar el perfil Docker `--profile ollama`)

### 1. Clonar el repositorio y configurar variables
```bash
git clone https://github.com/ErickEchea/AEGIS-Graph-Auditor.git
cd AEGIS-Graph-Auditor
cp .env.example .env
```

### 2. Descargar modelos locales en Ollama (sin APIs de pago)
```bash
ollama pull llama3.1:8b
ollama pull bge-m3
```
> **Recomendación para GPUs de 8 GB VRAM (Windows/host):** inicia Ollama con 1 modelo cargado y ventana de 4096 tokens para evitar contención de VRAM (ver [ADR-013](docs/DECISIONS_LOG.md)):
> ```powershell
> $env:OLLAMA_HOST="0.0.0.0:11434"
> $env:OLLAMA_CONTEXT_LENGTH="4096"
> $env:OLLAMA_MAX_LOADED_MODELS="1"
> ollama serve
> ```
> *(En Linux o entornos sin Ollama en host, establece `OLLAMA_BASE_URL=http://ollama:11434` en `.env` y levanta con `docker compose --profile ollama up -d --build --wait`.)*

### 3. Levantar los 6 servicios y aplicar esquemas
```bash
docker compose up -d --build --wait
docker exec aegis-backend alembic upgrade head
docker exec aegis-neo4j sh -c 'cypher-shell -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" -f /opt/aegis/neo4j/init_schema.cypher'
```

### 4. (Opcional) Poblar el espacio sintético de demostración
Carga 4 documentos sintéticos (contratos, adenda e informe técnico), ejecuta ingesta real, auditoría y genera un informe PDF de muestra en una organización aislada:
```bash
python infrastructure/scripts/seed_demo.py
```

### 5. Abrir la aplicación
- **Interfaz Web (Frontend + Proxy API)**: `http://127.0.0.1:8080`
- **Estado de servicios (`/health/ready`)**: `http://127.0.0.1:8080/api/v1/health/ready`
- **Documentación OpenAPI (modo desarrollo)**: `http://127.0.0.1:8000/docs`
- **Credenciales de demostración** *(tras ejecutar `seed_demo.py`)*: `demo.auditor@aegis-auditor.com` / `AegisDemo#2026`

---

## 🛠️ Stack Tecnológico

| Capa | Tecnologías |
| :--- | :--- |
| **Frontend** | React 19, TypeScript 5.8, Vite 6, Tailwind CSS v4, shadcn/ui (Radix), Lucide Icons, React Router v7, TanStack Query v5, Zustand v5, Cytoscape.js (`fcose`), Recharts, React Hook Form + Zod, `pdfjs-dist` |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async/sync), Alembic, Neo4j Driver, `neo4j-graphrag[ollama]`, PyMuPDF, `python-docx`, Tesseract OCR, `pwdlib[argon2]`, `rapidfuzz`, ReportLab, Celery, Redis |
| **Bases de Datos & IA** | PostgreSQL 16 (`pgcrypto`, `pg_trgm`), Neo4j 5.26 Community Edition (HNSW Vector + Lucene Full-Text), Redis 7.4 (AOF), Ollama Local (`llama3.1:8b` + `bge-m3` 1024d) |
| **Infraestructura & QA** | Docker Compose, Nginx 1.27 Alpine, Pytest, Ruff, Playwright (Chromium) |

---

## 📂 Estructura del Proyecto

```text
AEGIS-Graph-Auditor/
├── backend/                     # API FastAPI, GraphRAG, Auditoría, Informes PDF y Workers Celery
│   ├── app/
│   │   ├── api/v1/              # Routers REST v1 y middlewares de autorización RBAC
│   │   ├── auditing/            # Comparador, inconsistencias, relaciones ocultas y línea temporal
│   │   ├── core/                # Configuración, SQLAlchemy, logging estructurado y excepciones
│   │   ├── graph/               # Catálogo Cypher parametrizado + GraphExplorerService
│   │   ├── graphrag/            # Query Understanding, RRF, Citation Verifier y Engine
│   │   ├── ingestion/           # Pipeline de 10 fases (extractores, limpieza, chunking, NER/RE, ER)
│   │   ├── integrations/        # Adaptadores Neo4j, Ollama LLM/Embeddings, Redis y Antivirus port
│   │   ├── models/              # 20 modelos ORM PostgreSQL + ENUMs de dominio
│   │   ├── reports/             # Generador ReportLab PDF + servicio de descargas aisladas
│   │   ├── security/            # Argon2id, JWT, CSRF, rate limit, file validator y storage seguro
│   │   └── workers/             # Celery app, eventos SSE y tareas de ingesta/informes
│   ├── migrations/              # Migraciones Alembic
│   └── tests/                   # Suites unitarias, integración, seguridad OWASP y evaluación GraphRAG
├── frontend/                    # SPA SaaS React 19 + TypeScript + Tailwind v4 + Cytoscape.js
│   └── src/
│       ├── app/                 # Router, guards RBAC y AuthBootstrapper
│       ├── components/          # Primitivas shadcn/ui, CytoscapeGraphCanvas y DocumentViewerModal
│       ├── features/            # Dashboard, Projects, Documents, Intelligence, Graph, Entities, Findings, Comparator, Analytics, Reports, Admin
│       ├── layouts/             # Shell SaaS responsive (Dark/Light + Workspace switcher)
│       ├── services/            # Cliente HTTP con auto-refresh/CSRF y lector SSE autenticado
│       └── stores/              # Stores Zustand (authStore, uiStore)
├── infrastructure/              # Dockerfiles multi-stage, Nginx, init SQL/Cypher y seed_demo.py
├── tests/                       # Suite E2E Playwright y corpus sintético de demostración
├── docs/                        # Documentación técnica, operativa y capturas reales
├── docker-compose.yml           # Orquestación de los 6 servicios (+ perfil Ollama)
├── .env.example                 # Plantilla segura de variables de entorno
└── LICENSE                      # Licencia MIT
```

---

## 📚 Documentación Completa

| Guía | Contenido |
| :--- | :--- |
| [📐 Arquitectura del Sistema](docs/ARCHITECTURE.md) | Diseño modular, aislamiento de redes y responsabilidades por capa |
| [🗄️ Esquema de Base de Datos](docs/DATABASE_SCHEMA.md) | Modelo relacional PostgreSQL de 20 tablas e índices |
| [🕸️ Modelo de Grafo Neo4j](docs/GRAPH_SCHEMA.md) | Ontología `:Entity` / `:Claim` / `:Chunk`, constraints CE y consultas Cypher |
| [⚙️ Pipeline GraphRAG](docs/GRAPHRAG_PIPELINE.md) | Ingesta en 10 fases, recuperación híbrida RRF y verificación de citas |
| [🔌 Referencia API REST v1](docs/API.md) | Endpoints completos, roles mínimos y contratos JSON |
| [🔐 Seguridad OWASP](docs/SECURITY.md) | Controles criptográficos, multi-tenant, archivos maliciosos y anti-Prompt Injection |
| [🧪 Pruebas y Evaluación](docs/TESTING.md) | Comandos de pytest, seguridad OWASP, evaluación GraphRAG y Playwright E2E |
| [🐳 Guía de Despliegue](docs/DEPLOYMENT.md) | Operación con Docker Compose, GPU/Ollama, respaldos y troubleshooting |
| [📖 Manual de Usuario](docs/USER_GUIDE.md) | Recorrido funcional paso a paso para todos los roles |
| [📝 Registro de ADRs](docs/DECISIONS_LOG.md) | 15 decisiones arquitectónicas documentadas (`ADR-001` a `ADR-015`) |

---

## 📄 Licencia

Distribuido bajo licencia **MIT**. Consulta el archivo [LICENSE](LICENSE) para más detalles.
