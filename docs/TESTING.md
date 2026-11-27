# Guía de Pruebas, Seguridad y Evaluación GraphRAG — AEGIS GRAPH AUDITOR

---

## 1. Pirámide de Verificación Implementada

Todas las pruebas del proyecto ejecutan validaciones reales contra PostgreSQL 16, Neo4j 5.26 CE, Redis 7, Celery Worker, Nginx/Frontend y Ollama local (sin simulaciones en flujos críticos):

| Capa | Ubicación | Alcance |
| :--- | :--- | :--- |
| **Linting & Tipos** | `backend/app`, `frontend/src` | `ruff check app` (Python 3.12) y `tsc -b && vite build` (TypeScript estricto). |
| **Pruebas Unitarias** | `backend/tests/unit/` | Argon2id, JWT, validación de archivos y path traversal, extracción PDF/DOCX/OCR-fallback, limpieza, chunking estructural, alineación de citas, resolución de entidades, sanitizador Lucene, RRF, verificador de citas, comparador de cláusulas, detector de inconsistencias, línea temporal y generador PDF ReportLab. |
| **Integración Backend & Pipelines** | `backend/tests/integration/` | Fases 3 (Auth/RBAC/CRUD), 4 (Ingesta Celery + SSE + Merge), 5 (GraphRAG híbrido + anti-alucinación + Explorador), 7 (Auditoría inteligente + informes PDF asíncronos). |
| **Seguridad OWASP** | `backend/tests/security/` | Accesos sin auth (`401`), escalada RBAC (`403`), IDOR entre organizaciones (`404`), archivos maliciosos/ZIP bomb (`422`), SQL/Cypher/Lucene injection, **Prompt Injection embebida en PDF**, y purga tras borrado. |
| **Evaluación Cuantitativa GraphRAG** | `backend/tests/graphrag_eval/` | Corpus sintético etiquetado (PDF + DOCX + TXT) con *Ground Truth* midiendo 6 KPIs formales. |
| **E2E Navegador (Playwright)** | `tests/e2e/aegis.e2e.spec.ts` | Flujo completo de usuario en Chromium contra `http://127.0.0.1:8080`. |

---

## 2. Comandos Reproducibles de Ejecución

### Requisitos previos
Asegúrate de tener el stack activo (`docker compose up -d --wait`) y Ollama local respondiendo en el puerto `11434`.

### A. Linting Backend y Typecheck Frontend
```powershell
docker exec aegis-backend ruff check app
Set-Location frontend; npm run typecheck
```

### B. Pruebas Unitarias (Rápidas, < 5s)
```powershell
docker compose run --rm --no-deps `
  -v "${PWD}/backend/tests:/app/tests:ro" `
  -e APP_ENV=test -e PYTHONPATH=/app `
  backend pytest -v tests/unit
```

### C. Suite de Seguridad OWASP + Evaluación Cuantitativa GraphRAG
```powershell
docker compose run --rm --no-deps `
  -v "${PWD}/backend/tests:/app/tests:ro" `
  -e APP_ENV=test -e PYTHONPATH=/app `
  backend pytest -v -s tests/security tests/graphrag_eval
```

### D. Pruebas de Integración por Fase
```powershell
docker compose run --rm --no-deps `
  -v "${PWD}/backend/tests:/app/tests:ro" `
  -e APP_ENV=test -e PYTHONPATH=/app `
  backend pytest -v tests/integration/test_phase3_backend_api.py `
                   tests/integration/test_phase4_ingestion_e2e.py `
                   tests/integration/test_phase5_graphrag_e2e.py `
                   tests/integration/test_phase7_auditing_reports_e2e.py
```

### E. Suite E2E Full-Stack en Navegador (Playwright)
```powershell
Set-Location tests/e2e
npm install
npx playwright install chromium
npx playwright test
```

---

## 3. Resultados Verificados en Fase 8

- **Unitarias (`tests/unit`)**: `19/19 PASSED`
- **Seguridad OWASP (`tests/security`)**: `2/2 PASSED` (incluyendo neutralización de Prompt Injection embebida en PDF y aislamiento IDOR en 12 endpoints).
- **Evaluación Cuantitativa GraphRAG (`tests/graphrag_eval`)**: `1/1 PASSED` con métricas medidas en vivo sobre `llama3.1:8b` + `bge-m3`:
  - `retrieval_recall`: **1.00** (`>= 0.85`)
  - `entity_recall`: **0.75** (`>= 0.75`)
  - `relation_verifiability_precision`: **1.00** (`12/12` relaciones con cita verificada)
  - `citation_fidelity`: **1.00** (`3/3` citas en documentos activos y páginas válidas)
  - `cross_doc_discovery_accuracy`: **1.00**
  - `abstention_accuracy`: **1.00** (`2/2` consultas negativas con abstención determinista)
- **Playwright E2E (`tests/e2e/aegis.e2e.spec.ts`)**: `1/1 PASSED` (`2.1m`, `0 pageerror`) cubriendo registro, proyecto, carga documental, ingesta Celery, grafo Cytoscape, consulta GraphRAG, visor documental con cita resaltada, detector de inconsistencias, descarga de PDF ReportLab (`%PDF-`) y logout.
