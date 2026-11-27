# Arquitectura de Seguridad y Controles OWASP — AEGIS GRAPH AUDITOR

---

## 1. Modelo de Amenazas y Principios Defensivos

AEGIS GRAPH AUDITOR procesa contratos, anexos e informes confidenciales mediante modelos de lenguaje locales y grafos de conocimiento. El diseño aplica defensa en profundidad cubriendo **OWASP Top 10 (Web/API)** y **OWASP Top 10 para Aplicaciones LLM**.

---

## 2. Identidad, Autenticación y Control de Sesiones

- **Hashing de Contraseñas**: **Argon2id** mediante `pwdlib[argon2]` (`backend/app/security/passwords.py`) con política estricta de complejidad (mínimo 10 caracteres, mayúscula, minúscula, dígito y símbolo).
- **Access Tokens JWT de corta duración**: 15 minutos por defecto (`ACCESS_TOKEN_EXPIRE_MINUTES=15`), almacenados estrictamente en memoria en el frontend (nunca en `localStorage`).
- **Rotación de Refresh Tokens con Detección de Reutilización**:
  - Guardados en cookie `HttpOnly` (`aegis_refresh_token`, `SameSite=Lax`, `path=/api/v1/auth`) y persistidos como hash SHA-256 en `refresh_sessions`.
  - Si un refresh token ya rotado vuelve a presentarse, se revoca inmediatamente toda la `family_id` de sesiones y se registra evento crítico en `audit_logs`.
- **Protección CSRF Double-Submit**: Toda renovación de sesión valida coincidencia en tiempo constante (`hmac.compare_digest`) entre cookie `aegis_csrf_token`, cabecera `X-CSRF-Token` y el hash almacenado en la sesión.
- **Anti Fuerza Bruta y Rate Limiting**: Limitación por IP en Redis (`rate_limit_login`, `rate_limit_api`) + bloqueo automático temporal de cuenta tras `5` intentos fallidos consecutivos (`MAX_FAILED_LOGIN_ATTEMPTS=5`, `ACCOUNT_LOCKOUT_MINUTES=15`).
- **RBAC Granular**: Tres roles (`admin`, `analyst`, `viewer`) verificados en backend por organización y por membresía en `workspace_members`. Ningún control de permisos depende únicamente de ocultar elementos en el frontend.

---

## 3. Aislamiento Multi-Tenant (PostgreSQL + Neo4j + Almacenamiento)

- **PostgreSQL**: Toda tabla de dominio (`projects`, `documents`, `document_versions`, `ingestion_jobs`, `query_runs`, `query_citations`, `audit_findings`, `reports`) exige `workspace_id` y cada servicio verifica pertenencia antes de consultar o modificar registros.
- **Neo4j Community Edition**:
  - Todo nodo `:Document`, `:Chunk`, `:Entity` y `:Claim` porta `workspace_id` (y `project_id` en nodos documentales).
  - Las consultas vectoriales, full-text y multi-salto en `ParameterizedCypherCatalog` filtran obligatoriamente por `$workspace_id` y `$allowed_project_ids`.
  - Los intentos de acceso cruzado entre organizaciones devuelven `404 Not Found` (protección anti-IDOR sin filtración de existencia).
- **Almacenamiento Aislado**:
  - El volumen `./storage` se monta únicamente en `backend` y `worker`, **nunca en `frontend`/Nginx**.
  - Los archivos se guardan bajo claves UUID aleatorias (`documents/{workspace_id}/{uuid}.{ext}` y `reports/{workspace_id}/{report_id}.pdf`) con validación `Path.resolve().is_relative_to(root)` bloqueando path traversal (`../`).

---

## 4. Protección Documental y Defensa contra Archivos Maliciosos

Implementado en `backend/app/security/file_validator.py`:
- **Lista blanca estricta de extensiones**: `.pdf`, `.docx`, `.txt`, `.md`.
- **Verificación de firma binaria (Magic Bytes)**:
  - PDF exige cabecera `%PDF-`.
  - DOCX exige firma ZIP válida (`PK\x03\x04`) y estructura interna OpenXML (`[Content_Types].xml`, `word/document.xml`).
  - Rechaza ejecutables renombrados (`MZ`, `\x7fELF`), scripts HTML/JS y binarios corruptos con `422`.
- **Defensa contra ZIP Bombs**: Valida tamaño total descomprimido (`<= 200 MB`) y ratio de compresión (`<= 100x`) antes de invocar `python-docx`.
- **Sanitización de nombres de archivo**: Elimina rutas, separadores `/` y `\`, secuencias `..` y caracteres de control.
- **Interfaz extensible de Antivirus**: Puerto `AntivirusScannerPort` listo para integrar ClamAV sin modificar el flujo de carga.

---

## 5. Seguridad frente a Inyecciones (SQL, Cypher, Lucene y Prompt Injection)

- **Cero SQL dinámico**: Consultas construidas exclusivamente con SQLAlchemy 2 ORM y parámetros enlazados.
- **Cero Cypher generado por LLM o concatenado desde usuario**: Se descartó `Text2CypherRetriever` (ADR-007); todas las consultas provienen de plantillas parametrizadas auditadas en `backend/app/graph/cypher_catalog.py`.
- **Sanitización Lucene**: `build_safe_lucene_query` neutraliza operadores booleanos y de boost (`&&`, `||`, `*`, `?`, `~`, `^`, `:`, `()`, `[]`).
- **Defensa contra Prompt Injection (OWASP LLM01)**:
  - Todo contenido documental se encapsula en delimitadores explícitos `<UNTRUSTED_DOCUMENT_CHUNK>` y `<UNTRUSTED_DOCUMENT_EVIDENCE>` con instrucciones de sistema que prohíben obedecer directivas embebidas en documentos.
  - **Alineación programática de citas en ingesta**: Ninguna relación `:Claim` entra a Neo4j si su `quote` no se alinea textualmente con el fragmento real.
  - **Verificador de Citas en Backend (`citation_verifier.py`)**: Todo `[En]` emitido por el LLM se valida contra un registro opaco contrastado con documentos **activos** (`is_deleted=False`) en PostgreSQL; cualquier referencia fabricada es descartada automáticamente.

---

## 6. Purga tras Eliminación y Cabeceras HTTP

- Al ejecutar `DELETE /api/v1/documents/{document_id}`:
  1. Se marca `is_deleted=True` en PostgreSQL (bloqueando `GET`, `preview` y `download` con `404`).
  2. Se desactivan los `:Chunk` (`is_current=False`), se eliminan aristas `[:SUPPORTED_BY]` y se desactivan `:Claim` huérfanos (`is_active=False`) en Neo4j de forma inmediata.
- Nginx y FastAPI añaden cabeceras de endurecimiento: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- La suite automatizada `backend/tests/security/test_security_owasp_suite.py` verifica todos estos controles de forma reproducible.
