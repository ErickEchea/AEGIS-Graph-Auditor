# Referencia de API REST v1 — AEGIS GRAPH AUDITOR

> Base URL (desarrollo directo): `http://127.0.0.1:8000/api/v1`  
> Base URL (a través de Nginx): `http://127.0.0.1:8080/api/v1`  
> OpenAPI interactivo (modo `development`): `http://127.0.0.1:8000/docs`

---

## Convenciones de Autenticación y Seguridad

- **Bearer Token**: Todas las rutas protegidas requieren `Authorization: Bearer <access_token>`.
- **Refresh Cookie (`HttpOnly`) + CSRF Double-Submit**:
  - `POST /auth/login` y `POST /auth/register` emiten las cookies `aegis_refresh_token` (`HttpOnly`, `path=/api/v1/auth`) y `aegis_csrf_token`.
  - `POST /auth/refresh` exige tanto la cookie `aegis_refresh_token` como la cabecera `X-CSRF-Token` coincidente con `aegis_csrf_token`, aplicando **rotación inmediata** y **revocación de familia** ante reutilización.
- **Aislamiento Multi-Tenant**: Los recursos fuera del workspace u organización del usuario responden `404 Not Found` para evitar enumeración (anti-IDOR).
- **Formato de Error Estándar**:
  ```json
  {
    "error": {
      "code": "FORBIDDEN",
      "message": "Insufficient workspace permissions.",
      "correlation_id": "a7f2b5a8-..."
    }
  }
  ```

---

## 1. Salud y Disponibilidad (`Health`)

| Método | Ruta | Auth | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | Pública | Sonda de liveness del proceso FastAPI (`200 OK`). |
| `GET` | `/health/ready` | Pública | Verifica en tiempo real PostgreSQL, Neo4j, Redis y Ollama (incluyendo modelos disponibles). |

---

## 2. Autenticación, Sesiones y Contraseñas (`Authentication`)

| Método | Ruta | Auth / Rol | Descripción |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Pública (Rate Limited) | Registra usuario administrador, organización y workspace inicial (`201 Created`). |
| `POST` | `/auth/login` | Pública (Rate Limited + Lockout) | Inicia sesión con validación Argon2id y emite JWT + cookies (`200 OK`). |
| `POST` | `/auth/refresh` | Cookie + `X-CSRF-Token` | Rota refresh token y emite nuevo access token (`200 OK`). |
| `POST` | `/auth/logout` | Autenticado | Revoca sesión activa y limpia cookies (`200 OK`). |
| `GET` | `/auth/me` | Autenticado | Devuelve perfil del usuario autenticado (`UserOut`). |
| `GET` | `/auth/sessions` | Autenticado | Lista sesiones activas y revocadas del usuario. |
| `DELETE` | `/auth/sessions/{session_id}` | Autenticado | Revoca una sesión específica. |
| `POST` | `/auth/password-reset/request` | Pública (Rate Limited) | Genera token temporal de recuperación de un solo uso. |
| `POST` | `/auth/password-reset/confirm` | Pública | Confirma nueva contraseña y revoca sesiones activas. |
| `POST` | `/auth/change-password` | Autenticado | Cambia contraseña actual y revoca sesiones. |

---

## 3. Espacios de Trabajo y RBAC (`Workspaces`)

| Método | Ruta | Rol Mínimo | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/workspaces` | `viewer` | Lista espacios de trabajo autorizados con `my_role`. |
| `POST` | `/workspaces` | `admin` | Crea un workspace aislado con modelos LLM/embeddings y chunking configurables. |
| `GET` | `/workspaces/{workspace_id}` | `viewer` | Obtiene detalle y configuración del workspace. |
| `PATCH` | `/workspaces/{workspace_id}` | `admin` | Actualiza modelos LLM, embeddings, dimensión, `chunk_size`, `chunk_overlap`. |
| `GET` | `/workspaces/{workspace_id}/members` | `analyst` | Lista miembros y roles asignados en el workspace. |
| `POST` | `/workspaces/{workspace_id}/members` | `admin` | Asigna un usuario de la organización al workspace. |
| `PATCH` | `/workspaces/{workspace_id}/members/{target_user_id}` | `admin` | Cambia el rol de un miembro dentro del workspace. |
| `DELETE` | `/workspaces/{workspace_id}/members/{target_user_id}` | `admin` | Remueve un miembro del workspace. |

---

## 4. Proyectos (`Projects`)

| Método | Ruta | Rol Mínimo | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/workspaces/{workspace_id}/projects` | `viewer` | Lista paginada con búsqueda (`search`) y filtro `status` (`active`/`archived`). |
| `POST` | `/workspaces/{workspace_id}/projects` | `analyst` | Crea proyecto (`name`, `code`, `description`) y sincroniza nodo `:Project` en Neo4j. |
| `GET` | `/projects/{project_id}` | `viewer` | Detalle de proyecto con conteo real de documentos. |
| `PATCH` | `/projects/{project_id}` | `analyst` | Actualiza metadatos o archiva proyecto. |
| `DELETE` | `/projects/{project_id}` | `analyst` | Elimina proyecto vacío o controlado. |

---

## 5. Documentos, Versionado e Ingesta SSE (`Documents` & `Ingestion`)

| Método | Ruta | Rol Mínimo | Descripción |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects/{project_id}/documents/upload` | `analyst` | Carga múltiple (`multipart/form-data`, `files` + `classification`), valida firma binaria, deduplica por SHA-256 y encola ingesta Celery (`202 Accepted`). |
| `GET` | `/workspaces/{workspace_id}/documents` | `viewer` | Lista paginada con filtros `project_id`, `status`, `classification`, `search`, `sort_by`, `sort_order`. |
| `GET` | `/documents/{document_id}` | `viewer` | Detalle completo con lista de `versions`, `latest_job_id` y metadatos. |
| `PATCH` | `/documents/{document_id}` | `analyst` | Actualiza clasificación o nombre visible. |
| `POST` | `/documents/{document_id}/versions` | `analyst` | Carga nueva versión (`v+1`) preservando historial (`202 Accepted`). |
| `POST` | `/documents/{document_id}/reprocess` | `analyst` | Re-encola el pipeline completo de 10 fases (`202 Accepted`). |
| `GET` | `/documents/{document_id}/preview` | `viewer` | Devuelve texto extraído por rango de páginas (`page_from`, `page_to`, `version_id`). |
| `GET` | `/documents/{document_id}/download` | `viewer` | Descarga binaria autorizada desde almacenamiento aislado. |
| `DELETE` | `/documents/{document_id}` | `analyst` | Soft-delete en PostgreSQL + purga inmediata de fragmentos y claims huérfanos en Neo4j. |
| `GET` | `/documents/{document_id}/jobs` | `viewer` | Historial de jobs de ingesta y eventos por fase. |
| `GET` | `/ingestion/{job_id}` | `viewer` | Estado actual y métricas del job de ingesta. |
| `GET` | `/ingestion/{job_id}/stream` | `viewer` | Flujo **Server-Sent Events (SSE)** en tiempo real respaldado por Redis Pub/Sub. |
| `POST` | `/ingestion/{job_id}/cancel` | `analyst` | Cancela un job de ingesta no terminal y revoca la tarea Celery. |

---

## 6. Inteligencia GraphRAG (`GraphRAG Intelligence`)

| Método | Ruta | Rol Mínimo | Descripción |
| :--- | :--- | :--- | :--- |
| `POST` | `/graphrag/query` | `viewer` | Ejecuta el motor híbrido (Vector + Full-Text + Neo4j multi-salto + RRF + LLM local + Verificador de Citas) y devuelve respuesta, hallazgos, citas verificadas `[E1..En]` y subgrafo Cytoscape. |
| `GET` | `/graphrag/suggestions` | `viewer` | Sugerencias ejecutables enriquecidas con entidades reales del workspace. |
| `GET` | `/queries/sessions` | `viewer` | Historial de sesiones conversacionales del usuario en el workspace. |
| `GET` | `/queries/sessions/{session_id}` | `viewer` | Lista de turnos (`QueryRun`) de una sesión. |
| `GET` | `/queries/{query_run_id}` | `viewer` | Detalle inmutable de una ejecución GraphRAG con sus citas y snapshot de subgrafo. |

### Ejemplo de Solicitud `POST /api/v1/graphrag/query`
```json
{
  "workspace_id": "0643473a-c1b8-4bb7-80f7-1eae972889db",
  "project_id": "c30b33df-88ec-43a5-80aa-e4ea3dfb68d9",
  "question": "¿Qué proveedores comparten cláusulas de penalización similares con el Proyecto X y en qué documentos aparecen?",
  "top_k": 8,
  "max_hops": 2
}
```

---

## 7. Explorador del Grafo y Resolución de Entidades (`Knowledge Graph` & `Entity Resolution`)

| Método | Ruta | Rol Mínimo | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/graph/subgraph` | `viewer` | Subgrafo listo para Cytoscape.js con filtros `project_id`, `document_id`, `entity_types`, `predicates`, `search`, `center_entity_id`, `limit_nodes`. |
| `GET` | `/graph/entities/{entity_id}/expand` | `viewer` | Expande vecinos `+1 salto` de una entidad. |
| `GET` | `/graph/paths` | `viewer` | Camino más corto (`shortestPath`, máx. 3 saltos) entre `source_entity_id` y `target_entity_id`. |
| `GET` | `/entities` | `viewer` | Directorio paginado de entidades canónicas (`entity_type`, `search`). |
| `GET` | `/entities/{entity_id}` | `viewer` | Ficha completa: alias, documentos, relaciones salientes/entrantes con citas e historial de fusiones. |
| `GET` | `/relationships` | `viewer` | Listado paginado de relaciones verificadas `:Claim` con citas exactas. |
| `GET` | `/workspaces/{workspace_id}/entities/merge-candidates` | `viewer` | Cola de propuestas ambiguas de fusión de entidades (`status=pending`). |
| `POST` | `/workspaces/{workspace_id}/entities/merge-candidates/{candidate_id}/approve` | `analyst` | Aprueba fusión creando `[:MERGED_INTO]`, reasignando claims/menciones y registrando auditoría. |
| `POST` | `/workspaces/{workspace_id}/entities/merge-candidates/{candidate_id}/reject` | `analyst` | Marca dos entidades similares como distintas. |
| `GET` | `/workspaces/{workspace_id}/entities/merge-history` | `viewer` | Historial auditable de fusiones aplicadas. |

---

## 8. Auditoría Inteligente e Informes PDF (`Smart Auditing` & `Audit Reports`)

| Método | Ruta | Rol Mínimo | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/findings` | `viewer` | Lista paginada de hallazgos (`finding_type`, `severity`, `status`, `project_id`). |
| `PATCH` | `/findings/{finding_id}` | `analyst` | Actualiza estado de triaje (`open`, `reviewed`, `confirmed`, `dismissed`). |
| `POST` | `/findings/compare-clauses` | `viewer` | Compara cláusulas entre `document_a_id` y `document_b_id` (similitud semántica + léxica + diferencias textuales + aviso de no equivalencia jurídica). |
| `POST` | `/findings/detect-inconsistencies` | `analyst` | Detecta contradicciones cuantitativas/temporales entre documentos con `>= 2` evidencias contrapuestas. |
| `POST` | `/findings/detect-hidden-relationships` | `analyst` | Descubre conexiones indirectas multi-documento vía entidades puente en Neo4j. |
| `GET` | `/findings/timeline` | `viewer` | Construye línea temporal cronológica de fechas, vigencias y anomalías temporales. |
| `POST` | `/reports` | `analyst` | Solicita generación asíncrona de informe PDF ReportLab en Celery (`202 Accepted`). |
| `GET` | `/reports` | `viewer` | Lista informes PDF del workspace/proyecto. |
| `GET` | `/reports/{report_id}` | `viewer` | Estado, tamaño y SHA-256 del informe PDF. |
| `GET` | `/reports/{report_id}/download` | `viewer` | Descarga binaria autenticada (`application/pdf`) del informe completado. |

---

## 9. Administración y Analítica (`Administration & Analytics`)

| Método | Ruta | Rol Mínimo | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/analytics/workspaces/{workspace_id}/dashboard` | `viewer` | KPIs reales, series temporales, distribución de entidades Neo4j y feed de actividad. |
| `GET` | `/admin/users` | `admin` | Lista paginada de usuarios de la organización. |
| `POST` | `/admin/users` | `admin` | Crea usuario corporativo con rol asignado. |
| `PATCH` | `/admin/users/{target_user_id}` | `admin` | Modifica rol o suspende/reactiva usuario. |
| `GET` | `/admin/audit-logs` | `admin` | Registro inmutable de auditoría filtrable por `workspace_id` y `action`. |
| `GET` | `/admin/settings` | `admin` | Configuraciones globales de la organización. |
| `PUT` | `/admin/settings/{key}` | `admin` | Actualiza parámetro de configuración organizacional. |
